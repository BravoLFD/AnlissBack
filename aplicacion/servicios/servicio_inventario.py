from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.inventario import (
    CambioImportacion,
    EntradaMercanciaCrear,
    ErrorImportacion,
    InventarioActualizar,
    InventarioSalida,
    MovimientoInventarioCrear,
    MovimientoInventarioSalida,
    ResultadoImportacion,
)
from aplicacion.modelos.catalogo import Inventario, MovimientoInventario
from aplicacion.modelos.enumeraciones import TipoMovimiento
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado
from aplicacion.repositorios.repositorio_inventario import RepositorioInventario
from aplicacion.repositorios.repositorio_productos import RepositorioProductos
from aplicacion.utilidades.excel import (
    FORMATO_ENTERO,
    Columna,
    a_entero,
    agregar_hoja,
    leer_hoja_importacion,
    libro_a_bytes,
    normalizar_titulo,
)
from aplicacion.utilidades.paginacion import calcular_paginas

HOJA_INVENTARIO = "Inventario"
MOTIVO_IMPORTACION = "Importación desde Excel"
MAXIMO_FILAS_IMPORTACION = 5000

# El orden y los títulos son la plantilla de importación: si el usuario los
# conserva, el mismo archivo exportado se puede volver a subir.
COLUMNAS_INVENTARIO = [
    Columna("ID producto", 12),
    Columna("Producto", 38),
    Columna("Categoría", 20),
    Columna("Existencias", 13, FORMATO_ENTERO, editable=True),
    Columna("Mínimo", 11, FORMATO_ENTERO, editable=True),
    Columna("Estado", 12),
]
COLUMNA_ID = normalizar_titulo("ID producto")
COLUMNA_EXISTENCIAS = normalizar_titulo("Existencias")
COLUMNA_MINIMO = normalizar_titulo("Mínimo")


class ServicioInventario:
    def __init__(self, bd: Session) -> None:
        self.bd = bd
        self.inventario = RepositorioInventario(bd)
        self.productos = RepositorioProductos(bd)

    def _obtener_o_error(
        self, producto_id: int, *, para_actualizar: bool = False
    ) -> Inventario:
        inventario = self.inventario.obtener_por_producto(
            producto_id, para_actualizar=para_actualizar
        )
        if inventario is None:
            if self.productos.obtener(producto_id) is None:
                raise ErrorNoEncontrado("Producto no encontrado.")
            raise ErrorNoEncontrado(
                "El producto no tiene inventario inicializado."
            )
        return inventario

    def listar(
        self,
        *,
        busqueda: str | None = None,
        inventario_bajo: bool | None = None,
        pagina: int = 1,
        tamano_pagina: int = 20,
        orden: str = "nombre",
    ) -> Pagina[InventarioSalida]:
        elementos, total = self.inventario.listar(
            busqueda=busqueda,
            inventario_bajo=inventario_bajo,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            orden=orden,
        )
        return Pagina[InventarioSalida](
            elementos=[InventarioSalida.model_validate(item) for item in elementos],
            total=total,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            paginas=calcular_paginas(total, tamano_pagina),
        )

    def obtener(self, producto_id: int) -> InventarioSalida:
        return InventarioSalida.model_validate(self._obtener_o_error(producto_id))

    def listar_bajo_inventario(self) -> list[InventarioSalida]:
        return [
            InventarioSalida.model_validate(item)
            for item in self.inventario.listar_bajo_inventario()
        ]

    def listar_movimientos(
        self,
        *,
        producto_id: int | None = None,
        tipo_movimiento: str | None = None,
        pagina: int = 1,
        tamano_pagina: int = 20,
    ) -> Pagina[MovimientoInventarioSalida]:
        elementos, total = self.inventario.listar_movimientos(
            producto_id=producto_id,
            tipo_movimiento=tipo_movimiento,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
        )
        return Pagina[MovimientoInventarioSalida](
            elementos=[
                MovimientoInventarioSalida.model_validate(item) for item in elementos
            ],
            total=total,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            paginas=calcular_paginas(total, tamano_pagina),
        )

    def actualizar(
        self, producto_id: int, datos: InventarioActualizar
    ) -> InventarioSalida:
        cambios = datos.model_dump(exclude_unset=True)
        try:
            # La adquisición del bloqueo también forma parte de la transacción:
            # si falla, la sesión se limpia antes de propagar el error.
            inventario = self._obtener_o_error(producto_id, para_actualizar=True)
            if cambios.get("cantidad") is not None:
                objetivo = int(cambios["cantidad"])
                diferencia = objetivo - inventario.cantidad
                if diferencia > 0:
                    self._registrar_movimiento(
                        inventario,
                        TipoMovimiento.ENTRADA,
                        diferencia,
                        "Ajuste manual de inventario",
                    )
                elif diferencia < 0:
                    self._registrar_movimiento(
                        inventario,
                        TipoMovimiento.SALIDA,
                        abs(diferencia),
                        "Ajuste manual de inventario",
                    )
                inventario.cantidad = objetivo
            if cambios.get("cantidad_minima") is not None:
                inventario.cantidad_minima = int(cambios["cantidad_minima"])
            self.bd.commit()
        except Exception:
            self.bd.rollback()
            raise
        return InventarioSalida.model_validate(self._obtener_o_error(producto_id))

    def registrar_movimiento(
        self, datos: MovimientoInventarioCrear
    ) -> MovimientoInventarioSalida:
        try:
            inventario = self._obtener_o_error(
                datos.producto_id, para_actualizar=True
            )
            movimiento = self._registrar_movimiento(
                inventario,
                datos.tipo_movimiento,
                datos.cantidad,
                datos.motivo,
            )
            self.bd.commit()
        except Exception:
            self.bd.rollback()
            raise
        self.bd.refresh(movimiento)
        return MovimientoInventarioSalida.model_validate(movimiento)

    def registrar_entrada_mercancia(
        self, datos: EntradaMercanciaCrear
    ) -> list[MovimientoInventarioSalida]:
        """Registra todas las entradas en una transacción: o entran todas o ninguna."""
        try:
            movimientos = []
            for linea in sorted(datos.productos, key=lambda item: item.producto_id):
                inventario = self._obtener_o_error(
                    linea.producto_id, para_actualizar=True
                )
                movimientos.append(
                    self._registrar_movimiento(
                        inventario,
                        TipoMovimiento.ENTRADA,
                        linea.cantidad,
                        datos.motivo,
                    )
                )
            self.bd.commit()
        except Exception:
            self.bd.rollback()
            raise
        for movimiento in movimientos:
            self.bd.refresh(movimiento)
        return [MovimientoInventarioSalida.model_validate(m) for m in movimientos]

    # Excel -------------------------------------------------------------------

    def exportar_excel(
        self,
        *,
        busqueda: str | None = None,
        inventario_bajo: bool | None = None,
    ) -> bytes:
        elementos, _ = self.inventario.listar(
            busqueda=busqueda,
            inventario_bajo=inventario_bajo,
            pagina=1,
            tamano_pagina=MAXIMO_FILAS_IMPORTACION,
            orden="nombre",
        )
        libro = Workbook()
        filas = (
            [
                item.producto_id,
                item.nombre_producto,
                item.producto.categoria.nombre if item.producto.categoria else "",
                item.cantidad,
                item.cantidad_minima,
                "Bajo" if item.inventario_bajo else "Disponible",
            ]
            for item in elementos
        )
        agregar_hoja(libro, HOJA_INVENTARIO, COLUMNAS_INVENTARIO, filas, primera=True)
        instrucciones = libro.create_sheet("Cómo importar")
        for linea_texto in (
            ["Cómo actualizar el inventario con este archivo"],
            [],
            ["1. Cambia solo las columnas verdes: «Existencias» y «Mínimo»."],
            ["2. No borres, renombres ni muevas las columnas de la hoja «Inventario»."],
            ["3. No cambies el «ID producto»: es lo que identifica cada producto."],
            ["4. Deja una celda vacía si no quieres cambiar ese valor."],
            ["5. Guarda el archivo como .xlsx y súbelo en Inventario → Importar desde Excel."],
            [],
            ["Antes de guardar, el panel muestra qué cambiará para que lo revises."],
        ):
            instrucciones.append(linea_texto)
        instrucciones.column_dimensions["A"].width = 90
        return libro_a_bytes(libro)

    def importar_excel(
        self, contenido: bytes, *, confirmar: bool = False
    ) -> ResultadoImportacion:
        """Lee el Excel y calcula los cambios. Solo guarda si `confirmar` y no
        hay errores; en ese caso todo se aplica en una sola transacción."""
        hoja = leer_hoja_importacion(contenido, HOJA_INVENTARIO)
        filas = hoja.iter_rows(values_only=True)
        encabezados = next(filas, None)
        if not encabezados:
            return self._resultado_vacio(
                "La hoja está vacía. Usa el archivo que descargas con «Exportar a Excel»."
            )
        indices = {
            normalizar_titulo(titulo): posicion
            for posicion, titulo in enumerate(encabezados)
            if titulo is not None
        }
        faltantes = [
            columna.titulo
            for columna in COLUMNAS_INVENTARIO
            if normalizar_titulo(columna.titulo)
            in (COLUMNA_ID, COLUMNA_EXISTENCIAS, COLUMNA_MINIMO)
            and normalizar_titulo(columna.titulo) not in indices
        ]
        if faltantes:
            return self._resultado_vacio(
                "Faltan columnas en la primera fila: "
                + ", ".join(f"«{nombre}»" for nombre in faltantes)
                + ". Descarga de nuevo la plantilla y conserva sus columnas."
            )

        def celda(fila, clave):
            posicion = indices[clave]
            return fila[posicion] if posicion < len(fila) else None

        errores: list[ErrorImportacion] = []
        lecturas: list[tuple[int, int, int | None, int | None]] = []
        vistos: dict[int, int] = {}
        filas_leidas = 0
        for numero, fila in enumerate(filas, start=2):
            if fila is None or all(
                valor is None or (isinstance(valor, str) and not valor.strip())
                for valor in fila
            ):
                continue
            filas_leidas += 1
            if filas_leidas > MAXIMO_FILAS_IMPORTACION:
                errores.append(
                    ErrorImportacion(
                        mensaje=f"El archivo tiene más de {MAXIMO_FILAS_IMPORTACION} filas."
                    )
                )
                break
            try:
                producto_id = a_entero(celda(fila, COLUMNA_ID))
            except ValueError:
                producto_id = -1
            if producto_id is None or producto_id <= 0:
                errores.append(
                    ErrorImportacion(fila=numero, mensaje="El «ID producto» no es válido.")
                )
                continue
            if producto_id in vistos:
                errores.append(
                    ErrorImportacion(
                        fila=numero,
                        mensaje=f"El producto {producto_id} ya aparece en la fila {vistos[producto_id]}.",
                    )
                )
                continue
            vistos[producto_id] = numero
            valores = []
            for clave, nombre in (
                (COLUMNA_EXISTENCIAS, "Existencias"),
                (COLUMNA_MINIMO, "Mínimo"),
            ):
                try:
                    valor = a_entero(celda(fila, clave))
                except (ValueError, TypeError):
                    errores.append(
                        ErrorImportacion(
                            fila=numero,
                            mensaje=f"«{nombre}» debe ser un número entero.",
                        )
                    )
                    valor = None
                    valores.append("error")
                    continue
                if valor is not None and valor < 0:
                    errores.append(
                        ErrorImportacion(
                            fila=numero, mensaje=f"«{nombre}» no puede ser negativo."
                        )
                    )
                    valores.append("error")
                    continue
                valores.append(valor)
            if "error" in valores:
                continue
            lecturas.append((numero, producto_id, valores[0], valores[1]))

        ids = [producto_id for _, producto_id, _, _ in lecturas]
        # Al confirmar se bloquean las filas para que una venta simultánea no
        # deje el inventario a medias.
        encontrados = (
            self.inventario.obtener_para_actualizar_por_productos(ids)
            if confirmar
            else self._inventarios_por_productos(ids)
        )
        actuales = {item.producto_id: item for item in encontrados}

        cambios: list[CambioImportacion] = []
        sin_cambios = 0
        for numero, producto_id, cantidad, minimo in lecturas:
            inventario = actuales.get(producto_id)
            if inventario is None:
                errores.append(
                    ErrorImportacion(
                        fila=numero,
                        mensaje=f"No existe un producto con ID {producto_id}.",
                    )
                )
                continue
            nueva_cantidad = inventario.cantidad if cantidad is None else cantidad
            nuevo_minimo = inventario.cantidad_minima if minimo is None else minimo
            if (
                nueva_cantidad == inventario.cantidad
                and nuevo_minimo == inventario.cantidad_minima
            ):
                sin_cambios += 1
                continue
            cambios.append(
                CambioImportacion(
                    fila=numero,
                    producto_id=producto_id,
                    nombre_producto=inventario.nombre_producto,
                    cantidad_actual=inventario.cantidad,
                    cantidad_nueva=nueva_cantidad,
                    minimo_actual=inventario.cantidad_minima,
                    minimo_nuevo=nuevo_minimo,
                )
            )

        errores.sort(key=lambda error: (error.fila or 0))
        aplicado = False
        if confirmar and not errores and cambios:
            try:
                for cambio in cambios:
                    inventario = actuales[cambio.producto_id]
                    diferencia = cambio.cantidad_nueva - inventario.cantidad
                    if diferencia:
                        self._registrar_movimiento(
                            inventario,
                            TipoMovimiento.ENTRADA if diferencia > 0 else TipoMovimiento.SALIDA,
                            abs(diferencia),
                            MOTIVO_IMPORTACION,
                        )
                    inventario.cantidad_minima = cambio.minimo_nuevo
                self.bd.commit()
            except Exception:
                self.bd.rollback()
                raise
            aplicado = True
        elif confirmar:
            self.bd.rollback()

        return ResultadoImportacion(
            filas_leidas=min(filas_leidas, MAXIMO_FILAS_IMPORTACION),
            sin_cambios=sin_cambios,
            cambios=cambios,
            errores=errores,
            aplicado=aplicado,
        )

    def _inventarios_por_productos(self, productos_ids: list[int]) -> list[Inventario]:
        if not productos_ids:
            return []
        return list(
            self.bd.scalars(
                select(Inventario).where(Inventario.producto_id.in_(productos_ids))
            ).all()
        )

    @staticmethod
    def _resultado_vacio(mensaje: str) -> ResultadoImportacion:
        return ResultadoImportacion(
            filas_leidas=0,
            sin_cambios=0,
            cambios=[],
            errores=[ErrorImportacion(mensaje=mensaje)],
            aplicado=False,
        )

    def _registrar_movimiento(
        self,
        inventario: Inventario,
        tipo_movimiento: TipoMovimiento | str,
        cantidad: int,
        motivo: str | None,
    ) -> MovimientoInventario:
        tipo = (
            tipo_movimiento.value
            if hasattr(tipo_movimiento, "value")
            else str(tipo_movimiento)
        )
        if cantidad <= 0:
            raise ErrorConflicto(
                "La cantidad del movimiento debe ser mayor que cero."
            )

        if tipo == TipoMovimiento.SALIDA.value:
            if inventario.cantidad < cantidad:
                raise ErrorConflicto(
                    f"Existencias insuficientes. Disponible: {inventario.cantidad}."
                )
            inventario.cantidad -= cantidad
        else:
            inventario.cantidad += cantidad

        movimiento = MovimientoInventario(
            producto_id=inventario.producto_id,
            tipo_movimiento=tipo,
            cantidad=cantidad,
            existencia_resultante=inventario.cantidad,
            motivo=motivo,
        )
        self.bd.add(movimiento)
        return movimiento
