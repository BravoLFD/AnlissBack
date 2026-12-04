from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from aplicacion.modelos.catalogo import Categoria, Inventario, Producto
from aplicacion.modelos.multimedia import ImagenProducto


class RepositorioProductos:
    def __init__(self, bd: Session) -> None:
        self.bd = bd

    @staticmethod
    def _opciones_carga():
        return (
            selectinload(Producto.categoria),
            selectinload(Producto.inventario),
            selectinload(Producto.imagenes).selectinload(ImagenProducto.recurso),
        )

    def obtener(self, producto_id: int) -> Producto | None:
        return self.bd.scalar(
            select(Producto)
            .options(*self._opciones_carga())
            .where(Producto.id == producto_id)
        )

    def obtener_por_slug(self, slug: str) -> Producto | None:
        return self.bd.scalar(select(Producto).where(Producto.slug == slug))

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
                    Categoria.nombre.ilike(patron),
                    Producto.descripcion.ilike(patron),
                )
            )
        if categoria_id is not None:
            condiciones.append(Producto.categoria_id == categoria_id)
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

        base = select(Producto).join(Categoria, Producto.categoria_id == Categoria.id)
        consulta_conteo = select(func.count(Producto.id)).join(
            Categoria, Producto.categoria_id == Categoria.id
        )
        if une_inventario:
            base = base.join(Inventario, Inventario.producto_id == Producto.id)
            consulta_conteo = consulta_conteo.join(
                Inventario, Inventario.producto_id == Producto.id
            )

        if condiciones:
            base = base.where(*condiciones)
            consulta_conteo = consulta_conteo.where(*condiciones)

        if orden == "vitrina":
            base = base.order_by(
                Producto.orden.asc(), Categoria.orden.asc(), func.lower(Producto.nombre).asc()
            )
        elif orden == "precio_asc":
            base = base.order_by(Producto.precio.asc(), func.lower(Producto.nombre).asc())
        elif orden == "precio_desc":
            base = base.order_by(Producto.precio.desc(), func.lower(Producto.nombre).asc())
        elif orden == "recientes":
            base = base.order_by(Producto.creado_en.desc())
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

    def listar_para_publicar(self) -> list[Producto]:
        """Productos habilitados en el orden de vitrina: «Posición en la tienda» primero."""
        consulta = (
            select(Producto)
            .options(*self._opciones_carga())
            .join(Categoria, Producto.categoria_id == Categoria.id)
            .where(Producto.habilitado.is_(True))
            .order_by(Producto.orden.asc(), Categoria.orden.asc(), Producto.id.asc())
        )
        return list(self.bd.scalars(consulta).unique().all())
