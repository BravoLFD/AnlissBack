"""Variantes (SKU): alta, edición, edición rápida y baja.

Una variante siempre pertenece a un producto (``ModeloProducto``). Su nombre
se arma solo con el del producto y sus atributos, y su ``slug`` es el SKU en
minúsculas (lo usan los carritos guardados de la tienda).
"""

import re

from sqlalchemy import delete as borrar_filas
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina, UtilidadSalida
from aplicacion.esquemas.producto import (
    AtributosVariante,
    ProductoActualizar,
    ProductoCrear,
    ProductoRapido,
    ProductoSalida,
)
from aplicacion.modelos.catalogo import (
    DetalleVenta,
    Inventario,
    ModeloProducto,
    MovimientoInventario,
    Producto,
    etiqueta_variante,
)
from aplicacion.modelos.enumeraciones import TipoMovimiento
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado
from aplicacion.repositorios.repositorio_categorias import RepositorioCategorias
from aplicacion.repositorios.repositorio_inventario import RepositorioInventario
from aplicacion.repositorios.repositorio_modelos import RepositorioModelos
from aplicacion.repositorios.repositorio_productos import RepositorioProductos
from aplicacion.utilidades.paginacion import calcular_paginas
from aplicacion.utilidades.textos import generar_identificador_url

MOTIVO_AJUSTE_RAPIDO = "Ajuste rápido desde la lista de variantes"


def nombre_variante(nombre_modelo: str, color, material, estilo) -> str:
    etiqueta = etiqueta_variante(color, material, estilo)
    return f"{nombre_modelo} · {etiqueta}"[:160] if etiqueta else nombre_modelo[:160]


def _clave_atributos(color, material, estilo) -> tuple[str, str, str]:
    return tuple((valor or "").strip().lower() for valor in (color, material, estilo))


def _abreviar(texto: str | None, letras: int = 3) -> str:
    limpio = generar_identificador_url(texto or "").upper().replace("-", "")
    return limpio[:letras]


def sugerir_sku(nombre_modelo: str, color, material, estilo) -> str:
    """«Neceser», Gris, Lona → NEC-GRI-LON. Solo se usa si no escriben uno."""
    palabras = [p for p in re.split(r"\s+", nombre_modelo.strip()) if len(p) > 2][:2]
    partes = ["".join(_abreviar(p, 3) for p in palabras) or "PRD"]
    partes += [_abreviar(valor) for valor in (color, material, estilo) if valor]
    return "-".join(p for p in partes if p)[:36]


class ServicioProductos:
    def __init__(self, bd: Session) -> None:
        self.bd = bd
        self.productos = RepositorioProductos(bd)
        self.modelos = RepositorioModelos(bd)
        self.categorias = RepositorioCategorias(bd)
        self.inventario = RepositorioInventario(bd)

    # Consultas -----------------------------------------------------------
    def obtener_modelo(self, producto_id: int) -> Producto:
        producto = self.productos.obtener(producto_id)
        if producto is None:
            raise ErrorNoEncontrado("Variante no encontrada.")
        return producto

    def obtener(self, producto_id: int) -> ProductoSalida:
        return ProductoSalida.model_validate(self.obtener_modelo(producto_id))

    def listar(
        self,
        *,
        busqueda: str | None = None,
        categoria_id: int | None = None,
        modelo_id: int | None = None,
        habilitado: bool | None = None,
        inventario_bajo: bool | None = None,
        orden: str = "nombre",
        pagina: int = 1,
        tamano_pagina: int = 20,
    ) -> Pagina[ProductoSalida]:
        elementos, total = self.productos.listar(
            busqueda=busqueda,
            categoria_id=categoria_id,
            modelo_id=modelo_id,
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

    # Alta ------------------------------------------------------------------
    def crear(self, datos: ProductoCrear) -> ProductoSalida:
        """Crea una variante; sin ``modelo_id`` crea también su producto."""
        try:
            if datos.modelo_id is not None:
                modelo = self.modelos.obtener(datos.modelo_id)
                if modelo is None:
                    raise ErrorNoEncontrado("El producto seleccionado no existe.")
            else:
                if self.categorias.obtener(datos.categoria_id) is None:
                    raise ErrorNoEncontrado("La categoría seleccionada no existe.")
                if self.modelos.obtener_por_nombre(datos.nombre, datos.categoria_id):
                    raise ErrorConflicto(
                        "Ya existe un producto con ese nombre en la categoría: "
                        "agrégale la variante desde su ficha."
                    )
                modelo = ModeloProducto(
                    nombre=datos.nombre,
                    slug=self.slug_modelo_disponible(datos.slug or datos.nombre),
                    resumen=datos.resumen,
                    descripcion=datos.descripcion,
                    caracteristicas="\n".join(datos.caracteristicas),
                    insignia=datos.insignia,
                    orden=datos.orden,
                    categoria_id=datos.categoria_id,
                    activo=True,
                )
                self.bd.add(modelo)
                self.bd.flush()
            # Producto sencillo creado en un paso: conserva el identificador
            # de tienda basado en el nombre, como antes.
            slug_base = None if datos.modelo_id is not None else (datos.slug or datos.nombre)
            producto = self.agregar_variante(modelo, datos, slug_base=slug_base)
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible registrar la variante.") from exc
        except Exception:
            self.bd.rollback()
            raise
        return self.obtener(producto.id)

    def agregar_variante(
        self, modelo: ModeloProducto, datos: AtributosVariante, *, slug_base: str | None = None
    ) -> Producto:
        """Agrega una variante al producto sin confirmar la transacción."""
        clave = _clave_atributos(datos.color, datos.material, datos.estilo)
        for existente in modelo.variantes:
            if _clave_atributos(existente.color, existente.material, existente.estilo) == clave:
                raise ErrorConflicto(
                    f"«{modelo.nombre}» ya tiene esa variante (SKU {existente.sku})."
                )
        sku = datos.sku or self.sku_disponible(
            sugerir_sku(modelo.nombre, datos.color, datos.material, datos.estilo)
        )
        if self.productos.obtener_por_sku(sku) is not None:
            raise ErrorConflicto(f"El SKU {sku} ya está en uso.")

        producto = Producto(
            modelo=modelo,
            sku=sku,
            color=datos.color,
            material=datos.material,
            estilo=datos.estilo,
            nombre=nombre_variante(modelo.nombre, datos.color, datos.material, datos.estilo),
            slug=self.slug_variante_disponible(slug_base or sku),
            orden=datos.orden,
            costo=datos.costo,
            precio=datos.precio,
            categoria_id=modelo.categoria_id,
            habilitado=datos.habilitado,
        )
        producto.inventario = Inventario(
            cantidad=datos.existencia_inicial, cantidad_minima=datos.existencia_minima
        )
        self.bd.add(producto)
        self.bd.flush()
        if datos.existencia_inicial > 0:
            self.bd.add(
                MovimientoInventario(
                    producto_id=producto.id,
                    tipo_movimiento=TipoMovimiento.ENTRADA.value,
                    cantidad=datos.existencia_inicial,
                    existencia_resultante=datos.existencia_inicial,
                    motivo="Stock inicial",
                )
            )
        return producto

    # Edición ---------------------------------------------------------------
    def actualizar(self, producto_id: int, datos: ProductoActualizar) -> ProductoSalida:
        producto = self.obtener_modelo(producto_id)
        cambios = datos.model_dump(exclude_unset=True)
        existencia_minima = cambios.pop("existencia_minima", None)

        if cambios.get("sku") and cambios["sku"] != producto.sku:
            if self.productos.obtener_por_sku(cambios["sku"], excluir_id=producto.id):
                raise ErrorConflicto(f"El SKU {cambios['sku']} ya está en uso.")
        else:
            cambios.pop("sku", None)

        atributos = {
            campo: cambios.get(campo, getattr(producto, campo))
            for campo in ("color", "material", "estilo")
        }
        if any(campo in cambios for campo in atributos):
            clave = _clave_atributos(**atributos)
            for otra in producto.modelo.variantes:
                if otra.id != producto.id and _clave_atributos(
                    otra.color, otra.material, otra.estilo
                ) == clave:
                    raise ErrorConflicto(f"Ya existe esa variante (SKU {otra.sku}).")
            cambios["nombre"] = nombre_variante(producto.modelo.nombre, **atributos)

        for campo, valor in cambios.items():
            setattr(producto, campo, valor)
        if existencia_minima is not None:
            if producto.inventario is None:
                producto.inventario = Inventario(cantidad=0, cantidad_minima=existencia_minima)
            else:
                producto.inventario.cantidad_minima = existencia_minima

        try:
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible actualizar la variante.") from exc
        except Exception:
            self.bd.rollback()
            raise
        return self.obtener(producto.id)

    def editar_rapido(self, producto_id: int, datos: ProductoRapido) -> ProductoSalida:
        """Precio, existencias y visibilidad en una sola transacción.

        La existencia nueva es la cantidad contada: la diferencia queda como
        entrada o salida de inventario para no perder la trazabilidad.
        """
        try:
            producto = self.obtener_modelo(producto_id)
            # Primero el bloqueo (relee la fila y la variante): los cambios de
            # precio y visibilidad van después para que no se pisen.
            inventario = (
                self.inventario.obtener_por_producto(producto_id, para_actualizar=True)
                if datos.existencia is not None
                else None
            )
            if datos.precio is not None:
                producto.precio = datos.precio
            if datos.habilitado is not None:
                producto.habilitado = datos.habilitado
            if datos.existencia is not None:
                if inventario is None:
                    inventario = Inventario(producto_id=producto_id, cantidad=0, cantidad_minima=0)
                    self.bd.add(inventario)
                diferencia = datos.existencia - inventario.cantidad
                inventario.cantidad = datos.existencia
                if diferencia:
                    self.bd.add(
                        MovimientoInventario(
                            producto_id=producto_id,
                            tipo_movimiento=(
                                TipoMovimiento.ENTRADA if diferencia > 0 else TipoMovimiento.SALIDA
                            ).value,
                            cantidad=abs(diferencia),
                            existencia_resultante=datos.existencia,
                            motivo=MOTIVO_AJUSTE_RAPIDO,
                        )
                    )
            self.bd.commit()
        except Exception:
            self.bd.rollback()
            raise
        self.bd.expire_all()
        return self.obtener(producto_id)

    def eliminar(self, producto_id: int) -> None:
        """Borra la variante con su inventario y su historial de stock.

        Solo se impide si aparece en algún pedido (de cualquier estado): el
        pedido la necesita para seguir mostrando qué se vendió.
        """
        producto = self.obtener_modelo(producto_id)
        if self.tiene_pedidos([producto_id]):
            raise ErrorConflicto(
                "Esta variante aparece en pedidos y no se puede eliminar. "
                "Para que deje de venderse, apaga su interruptor «Tienda»."
            )
        try:
            self.borrar_movimientos([producto_id])
            self.bd.delete(producto)
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible eliminar la variante.") from exc
        except Exception:
            self.bd.rollback()
            raise

    def tiene_pedidos(self, producto_ids: list[int]) -> bool:
        if not producto_ids:
            return False
        consulta = select(DetalleVenta.id).where(DetalleVenta.producto_id.in_(producto_ids)).limit(1)
        return self.bd.scalar(consulta) is not None

    def borrar_movimientos(self, producto_ids: list[int]) -> None:
        """Quita el historial de stock de variantes que se van a borrar."""
        if producto_ids:
            self.bd.execute(
                borrar_filas(MovimientoInventario).where(
                    MovimientoInventario.producto_id.in_(producto_ids)
                )
            )

    # Identificadores -------------------------------------------------------
    def sku_disponible(self, base: str) -> str:
        raiz = (base or "PRD").upper()[:36]
        candidato, n = raiz, 2
        while self.productos.obtener_por_sku(candidato) is not None:
            candidato = f"{raiz}-{n}"
            n += 1
        return candidato

    def slug_variante_disponible(self, base: str, excluir_id: int | None = None) -> str:
        raiz = generar_identificador_url(base) or "variante"
        candidato, n = raiz, 2
        while True:
            existente = self.productos.obtener_por_slug(candidato)
            if existente is None or existente.id == excluir_id:
                return candidato
            candidato = f"{raiz}-{n}"
            n += 1

    def slug_modelo_disponible(self, base: str, excluir_id: int | None = None) -> str:
        raiz = (generar_identificador_url(base) or "producto")[:110]
        candidato, n = raiz, 2
        while True:
            existente = self.modelos.obtener_por_slug(candidato)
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
