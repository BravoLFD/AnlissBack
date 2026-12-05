from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from aplicacion.modelos.catalogo import Categoria, Inventario, ModeloProducto, Producto
from aplicacion.modelos.multimedia import ImagenProducto


class RepositorioModelos:
    """Consultas de productos (modelos) con sus variantes y fotos."""

    def __init__(self, bd: Session) -> None:
        self.bd = bd

    @staticmethod
    def _opciones_carga():
        return (
            selectinload(ModeloProducto.categoria),
            selectinload(ModeloProducto.variantes).selectinload(Producto.inventario),
            selectinload(ModeloProducto.imagenes).selectinload(ImagenProducto.recurso),
        )

    def obtener(self, modelo_id: int) -> ModeloProducto | None:
        return self.bd.scalar(
            select(ModeloProducto)
            .options(*self._opciones_carga())
            .where(ModeloProducto.id == modelo_id)
        )

    def obtener_por_slug(self, slug: str) -> ModeloProducto | None:
        return self.bd.scalar(select(ModeloProducto).where(ModeloProducto.slug == slug))

    def obtener_por_nombre(
        self, nombre: str, categoria_id: int, excluir_id: int | None = None
    ) -> ModeloProducto | None:
        consulta = select(ModeloProducto).where(
            func.lower(ModeloProducto.nombre) == nombre.strip().lower(),
            ModeloProducto.categoria_id == categoria_id,
        )
        if excluir_id is not None:
            consulta = consulta.where(ModeloProducto.id != excluir_id)
        return self.bd.scalar(consulta)

    def listar(
        self,
        *,
        busqueda: str | None = None,
        categoria_id: int | None = None,
        activo: bool | None = None,
        agotado: bool | None = None,
        orden: str = "vitrina",
        pagina: int = 1,
        tamano_pagina: int = 20,
    ) -> tuple[list[ModeloProducto], int]:
        condiciones = []
        if busqueda:
            patron = f"%{busqueda.strip()}%"
            # También encuentra el producto por el SKU o el color de una variante.
            variante_coincide = exists().where(
                Producto.modelo_id == ModeloProducto.id,
                or_(Producto.sku.ilike(patron), Producto.color.ilike(patron)),
            )
            condiciones.append(
                or_(
                    ModeloProducto.nombre.ilike(patron),
                    Categoria.nombre.ilike(patron),
                    variante_coincide,
                )
            )
        if categoria_id is not None:
            condiciones.append(ModeloProducto.categoria_id == categoria_id)
        if activo is not None:
            condiciones.append(ModeloProducto.activo.is_(activo))
        if agotado is not None:
            con_existencias = exists().where(
                Producto.modelo_id == ModeloProducto.id,
                Producto.habilitado.is_(True),
                Inventario.producto_id == Producto.id,
                Inventario.cantidad > 0,
            )
            condiciones.append(~con_existencias if agotado else con_existencias)

        base = select(ModeloProducto).join(Categoria, ModeloProducto.categoria_id == Categoria.id)
        conteo = select(func.count(ModeloProducto.id)).join(
            Categoria, ModeloProducto.categoria_id == Categoria.id
        )
        if condiciones:
            base = base.where(*condiciones)
            conteo = conteo.where(*condiciones)

        if orden == "nombre":
            base = base.order_by(func.lower(ModeloProducto.nombre).asc())
        elif orden == "recientes":
            base = base.order_by(ModeloProducto.creado_en.desc(), ModeloProducto.id.desc())
        else:
            base = base.order_by(
                ModeloProducto.orden.asc(), Categoria.orden.asc(), ModeloProducto.id.asc()
            )

        total = int(self.bd.scalar(conteo) or 0)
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

    def listar_para_publicar(self) -> list[ModeloProducto]:
        """Productos activos en el orden de vitrina («Posición en la tienda» primero)."""
        consulta = (
            select(ModeloProducto)
            .options(*self._opciones_carga())
            .join(Categoria, ModeloProducto.categoria_id == Categoria.id)
            .where(ModeloProducto.activo.is_(True))
            .order_by(ModeloProducto.orden.asc(), Categoria.orden.asc(), ModeloProducto.id.asc())
        )
        return list(self.bd.scalars(consulta).unique().all())
