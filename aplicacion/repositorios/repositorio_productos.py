from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from aplicacion.modelos.catalogo import Categoria, Inventario, ModeloProducto, Producto
from aplicacion.modelos.multimedia import ImagenProducto


class RepositorioProductos:
    """Consultas de variantes (cada fila de ``productos`` es un SKU)."""

    def __init__(self, bd: Session) -> None:
        self.bd = bd

    @staticmethod
    def _opciones_carga():
        return (
            selectinload(Producto.categoria),
            selectinload(Producto.inventario),
            selectinload(Producto.modelo)
            .selectinload(ModeloProducto.imagenes)
            .selectinload(ImagenProducto.recurso),
        )

    def obtener(self, producto_id: int) -> Producto | None:
        return self.bd.scalar(
            select(Producto)
            .options(*self._opciones_carga())
            .where(Producto.id == producto_id)
        )

    def obtener_por_slug(self, slug: str) -> Producto | None:
        return self.bd.scalar(select(Producto).where(Producto.slug == slug))

    def obtener_por_sku(self, sku: str, excluir_id: int | None = None) -> Producto | None:
        consulta = select(Producto).where(func.upper(Producto.sku) == sku.strip().upper())
        if excluir_id is not None:
            consulta = consulta.where(Producto.id != excluir_id)
        return self.bd.scalar(consulta)

    def obtener_por_nombre(
        self, nombre: str, excluir_id: int | None = None
    ) -> Producto | None:
        consulta = select(Producto).where(
            func.lower(Producto.nombre) == nombre.strip().lower()
        )
        if excluir_id is not None:
            consulta = consulta.where(Producto.id != excluir_id)
        return self.bd.scalar(consulta)

    def listar(
        self,
        *,
        busqueda: str | None = None,
        categoria_id: int | None = None,
        modelo_id: int | None = None,
        nombre_categoria: str | None = None,
        habilitado: bool | None = None,
        inventario_bajo: bool | None = None,
        orden: str = "nombre",
        pagina: int = 1,
        tamano_pagina: int = 20,
    ) -> tuple[list[Producto], int]:
        condiciones = []
        une_inventario = False

        if busqueda:
            patron = f"%{busqueda.strip()}%"
            condiciones.append(
                or_(
                    Producto.nombre.ilike(patron),
                    Producto.sku.ilike(patron),
                    Producto.color.ilike(patron),
                    Producto.material.ilike(patron),
                    Producto.estilo.ilike(patron),
                    ModeloProducto.nombre.ilike(patron),
                    Categoria.nombre.ilike(patron),
                )
            )
        if categoria_id is not None:
            condiciones.append(Producto.categoria_id == categoria_id)
        if modelo_id is not None:
            condiciones.append(Producto.modelo_id == modelo_id)
        if nombre_categoria:
            condiciones.append(
                func.lower(Categoria.nombre) == nombre_categoria.strip().lower()
            )
        if habilitado is not None:
            condiciones.append(Producto.habilitado.is_(habilitado))
        if inventario_bajo is not None:
            une_inventario = True
            if inventario_bajo:
                condiciones.append(Inventario.cantidad <= Inventario.cantidad_minima)
            else:
                condiciones.append(Inventario.cantidad > Inventario.cantidad_minima)

        def unir(consulta):
            consulta = consulta.join(Categoria, Producto.categoria_id == Categoria.id).join(
                ModeloProducto, Producto.modelo_id == ModeloProducto.id
            )
            if une_inventario or orden in ("existencia_asc", "existencia_desc"):
                consulta = consulta.outerjoin(Inventario, Inventario.producto_id == Producto.id)
            return consulta

        base = unir(select(Producto))
        consulta_conteo = unir(select(func.count(Producto.id)))
        if condiciones:
            base = base.where(*condiciones)
            consulta_conteo = consulta_conteo.where(*condiciones)

        if orden == "vitrina":
            base = base.order_by(
                ModeloProducto.orden.asc(),
                Categoria.orden.asc(),
                ModeloProducto.id.asc(),
                Producto.orden.asc(),
                Producto.id.asc(),
            )
        elif orden == "precio_asc":
            base = base.order_by(Producto.precio.asc(), func.lower(Producto.nombre).asc())
        elif orden == "precio_desc":
            base = base.order_by(Producto.precio.desc(), func.lower(Producto.nombre).asc())
        elif orden == "existencia_asc":
            base = base.order_by(
                func.coalesce(Inventario.cantidad, 0).asc(), func.lower(Producto.nombre).asc()
            )
        elif orden == "existencia_desc":
            base = base.order_by(
                func.coalesce(Inventario.cantidad, 0).desc(), func.lower(Producto.nombre).asc()
            )
        elif orden == "sku":
            base = base.order_by(Producto.sku.asc())
        elif orden == "recientes":
            base = base.order_by(Producto.creado_en.desc(), Producto.id.desc())
        else:
            base = base.order_by(func.lower(Producto.nombre).asc())

        total = int(self.bd.scalar(consulta_conteo) or 0)
        elementos = list(
            self.bd.scalars(
                base.options(*self._opciones_carga())
                .offset((pagina - 1) * tamano_pagina)
                .limit(tamano_pagina)
            )
            .unique()
            .all()
        )
        return elementos, total

    def listar_para_rentabilidad(
        self, *, solo_habilitados: bool = False
    ) -> list[Producto]:
        consulta = select(Producto).options(*self._opciones_carga()).join(
            Categoria, Producto.categoria_id == Categoria.id
        )
        if solo_habilitados:
            consulta = consulta.where(Producto.habilitado.is_(True))
        consulta = consulta.order_by(func.lower(Producto.nombre).asc())
        return list(self.bd.scalars(consulta).unique().all())
