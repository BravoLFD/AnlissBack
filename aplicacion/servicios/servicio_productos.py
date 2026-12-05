from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina, UtilidadSalida
from aplicacion.esquemas.producto import (
    ProductoActualizar,
    ProductoCrear,
    ProductoSalida,
    validar_grupo_y_opcion,
)
from aplicacion.modelos.catalogo import Inventario, MovimientoInventario, Producto
from aplicacion.modelos.enumeraciones import TipoMovimiento
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado, ErrorValidacion
from aplicacion.repositorios.repositorio_categorias import RepositorioCategorias
from aplicacion.repositorios.repositorio_productos import RepositorioProductos
from aplicacion.utilidades.paginacion import calcular_paginas
from aplicacion.utilidades.textos import generar_identificador_url


class ServicioProductos:
    def __init__(self, bd: Session) -> None:
        self.bd = bd
        self.productos = RepositorioProductos(bd)
        self.categorias = RepositorioCategorias(bd)

    def obtener_modelo(self, producto_id: int) -> Producto:
        producto = self.productos.obtener(producto_id)
        if producto is None:
            raise ErrorNoEncontrado("Producto no encontrado.")
        return producto

    def obtener(self, producto_id: int) -> ProductoSalida:
        return ProductoSalida.model_validate(self.obtener_modelo(producto_id))

    def listar(
        self,
        *,
        busqueda: str | None = None,
        categoria_id: int | None = None,
        habilitado: bool | None = None,
        inventario_bajo: bool | None = None,
        orden: str = "nombre",
        pagina: int = 1,
        tamano_pagina: int = 20,
    ) -> Pagina[ProductoSalida]:
        elementos, total = self.productos.listar(
            busqueda=busqueda,
            categoria_id=categoria_id,
            habilitado=habilitado,
            inventario_bajo=inventario_bajo,
            orden=orden,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
        )
        return Pagina[ProductoSalida](
            elementos=[ProductoSalida.model_validate(item) for item in elementos],
            total=total,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            paginas=calcular_paginas(total, tamano_pagina),
        )

    def crear(self, datos: ProductoCrear) -> ProductoSalida:
        categoria = self.categorias.obtener(datos.categoria_id)
        if categoria is None:
            raise ErrorNoEncontrado("La categoría seleccionada no existe.")
        if self.productos.obtener_por_nombre(datos.nombre):
            raise ErrorConflicto("Ya existe un producto con ese nombre.")
        slug = self._slug_disponible(datos.slug or datos.nombre)

        producto = Producto(
            nombre=datos.nombre,
            slug=slug,
            resumen=datos.resumen,
            descripcion=datos.descripcion,
            caracteristicas="\n".join(datos.caracteristicas),
            insignia=datos.insignia,
            nota_stock=datos.nota_stock,
            grupo=datos.grupo,
            opcion=datos.opcion,
            orden=datos.orden,
            costo=datos.costo,
            precio=datos.precio,
            categoria_id=datos.categoria_id,
            habilitado=datos.habilitado,
        )
        inventario = Inventario(
            cantidad=datos.existencia_inicial,
            cantidad_minima=datos.existencia_minima,
        )
        producto.inventario = inventario
        try:
            self.bd.add(producto)
            self.bd.flush()
            if datos.existencia_inicial > 0:
                self.bd.add(
                    MovimientoInventario(
                        producto_id=producto.id,
                        tipo_movimiento=TipoMovimiento.ENTRADA.value,
                        cantidad=datos.existencia_inicial,
                        existencia_resultante=inventario.cantidad,
                        motivo="Stock inicial",
                    )
                )
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible registrar el producto.") from exc
        except Exception:
            self.bd.rollback()
            raise
        return self.obtener(producto.id)

    def actualizar(
        self, producto_id: int, datos: ProductoActualizar
    ) -> ProductoSalida:
        producto = self.obtener_modelo(producto_id)
        cambios = datos.model_dump(exclude_unset=True)
        existencia_minima = cambios.pop("existencia_minima", None)

        if "categoria_id" in cambios and cambios["categoria_id"] is not None:
            categoria = self.categorias.obtener(cambios["categoria_id"])
            if categoria is None:
                raise ErrorNoEncontrado("La categoría seleccionada no existe.")
        else:
            categoria = producto.categoria

        nuevo_nombre = cambios.get("nombre") or producto.nombre
        if nuevo_nombre.strip().lower() != producto.nombre.lower():
            duplicado = self.productos.obtener_por_nombre(
                nuevo_nombre, excluir_id=producto.id
            )
            if duplicado is not None:
                raise ErrorConflicto("Ya existe un producto con ese nombre.")
        if cambios.get("slug"):
            cambios["slug"] = self._slug_disponible(cambios["slug"], excluir_id=producto.id)
        else:
            cambios.pop("slug", None)
        if "caracteristicas" in cambios:
            cambios["caracteristicas"] = "\n".join(cambios["caracteristicas"] or [])

        grupo = cambios.get("grupo", producto.grupo)
        opcion = cambios.get("opcion", producto.opcion)
        try:
            validar_grupo_y_opcion(grupo, opcion)
        except ValueError as exc:
            raise ErrorValidacion(str(exc)) from exc

        for campo, valor in cambios.items():
            setattr(producto, campo, valor)

        if existencia_minima is not None:
            if producto.inventario is None:
                producto.inventario = Inventario(
                    cantidad=0, cantidad_minima=existencia_minima
                )
            else:
                producto.inventario.cantidad_minima = existencia_minima

        try:
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible actualizar el producto.") from exc
        except Exception:
            self.bd.rollback()
            raise
        return self.obtener(producto.id)

    def eliminar(self, producto_id: int) -> None:
        producto = self.obtener_modelo(producto_id)
        self.bd.delete(producto)
        try:
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto(
                "No puedes eliminar un producto con ventas registradas. "
                "Deshabilítalo en su lugar."
            ) from exc

    def _slug_disponible(self, base: str, excluir_id: int | None = None) -> str:
        """Genera un slug único a partir del texto dado (agrega -2, -3…)."""
        raiz = generar_identificador_url(base) or "producto"
        candidato, n = raiz, 2
        while True:
            existente = self.productos.obtener_por_slug(candidato)
            if existente is None or existente.id == excluir_id:
                return candidato
            candidato = f"{raiz}-{n}"
            n += 1

    def utilidad(self, producto_id: int) -> UtilidadSalida:
        producto = self.obtener_modelo(producto_id)
        return UtilidadSalida(
            producto_id=producto.id,
            nombre_producto=producto.nombre,
            costo=float(producto.costo),
            precio=float(producto.precio),
            utilidad_estimada=producto.utilidad_estimada,
            margen_utilidad=producto.margen_utilidad,
        )
