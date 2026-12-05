from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from aplicacion.modelos.catalogo import (
    Categoria,
    Inventario,
    MovimientoInventario,
    Producto,
)


class RepositorioInventario:
    def __init__(self, bd: Session) -> None:
        self.bd = bd

    @staticmethod
    def _opciones_carga():
        return (selectinload(Inventario.producto).selectinload(Producto.categoria),)

    def obtener_por_producto(
        self, producto_id: int, *, para_actualizar: bool = False
    ) -> Inventario | None:
        consulta = select(Inventario).where(Inventario.producto_id == producto_id)
        if para_actualizar:
            # Inventario.producto y Producto.categoria usan lazy="joined", por lo
            # que la consulta incluye LEFT OUTER JOIN. PostgreSQL rechaza un
            # FOR UPDATE sin OF cuando el bloqueo alcanza el lado anulable de
            # esos joins. Bloquear solo la fila de inventario evita el error.
            # populate_existing: si la fila ya estaba cargada en la sesión, se
            # relee bajo el bloqueo para no trabajar con una cantidad vieja.
            consulta = consulta.with_for_update(of=Inventario).execution_options(
                populate_existing=True
            )
        return self.bd.scalar(consulta)

    def obtener_para_actualizar_por_productos(
        self, productos_ids: list[int]
    ) -> list[Inventario]:
        if not productos_ids:
            return []
        consulta = (
            select(Inventario)
            .where(Inventario.producto_id.in_(productos_ids))
            .with_for_update(of=Inventario)
            .execution_options(populate_existing=True)
        )
        return list(self.bd.scalars(consulta).all())

    def listar(
        self,
        *,
        busqueda: str | None = None,
        inventario_bajo: bool | None = None,
        pagina: int = 1,
        tamano_pagina: int = 20,
        orden: str = "nombre",
    ) -> tuple[list[Inventario], int]:
        condiciones = []
        if busqueda:
            patron = f"%{busqueda.strip()}%"
            condiciones.append(
                (Producto.nombre.ilike(patron))
                | (Producto.sku.ilike(patron))
                | (Categoria.nombre.ilike(patron))
            )
        if inventario_bajo is not None:
            if inventario_bajo:
                condiciones.append(Inventario.cantidad <= Inventario.cantidad_minima)
            else:
                condiciones.append(Inventario.cantidad > Inventario.cantidad_minima)

        base = (
            select(Inventario)
            .join(Producto, Inventario.producto_id == Producto.id)
            .join(Categoria, Producto.categoria_id == Categoria.id)
        )
        consulta_conteo = (
            select(func.count(Inventario.id))
            .join(Producto, Inventario.producto_id == Producto.id)
            .join(Categoria, Producto.categoria_id == Categoria.id)
        )
        if condiciones:
            base = base.where(*condiciones)
            consulta_conteo = consulta_conteo.where(*condiciones)

        if orden == "cantidad_asc":
            criterio = (Inventario.cantidad.asc(), Inventario.id.asc())
        elif orden == "cantidad_desc":
            criterio = (Inventario.cantidad.desc(), Inventario.id.desc())
        else:
            # "nombre" y cualquier valor heredado conservan el orden histórico,
            # ahora con desempate estable por id.
            criterio = (func.lower(Producto.nombre).asc(), Inventario.id.asc())

        base = base.options(*self._opciones_carga()).order_by(*criterio)
        total = int(self.bd.scalar(consulta_conteo) or 0)
        elementos = list(
            self.bd.scalars(
                base.offset((pagina - 1) * tamano_pagina).limit(tamano_pagina)
            ).all()
        )
        return elementos, total

    def listar_bajo_inventario(self, limite: int = 100) -> list[Inventario]:
        return list(
            self.bd.scalars(
                select(Inventario)
                .options(*self._opciones_carga())
                .where(Inventario.cantidad <= Inventario.cantidad_minima)
                .order_by(
                    Inventario.cantidad.asc(), Inventario.cantidad_minima.desc()
                )
                .limit(limite)
            ).all()
        )

    def contar_bajo_inventario(self) -> int:
        return int(
            self.bd.scalar(
                select(func.count(Inventario.id)).where(
                    Inventario.cantidad <= Inventario.cantidad_minima
                )
            )
            or 0
        )

    def listar_movimientos(
        self,
        *,
        producto_id: int | None = None,
        tipo_movimiento: str | None = None,
        pagina: int = 1,
        tamano_pagina: int = 20,
    ) -> tuple[list[MovimientoInventario], int]:
        condiciones = []
        if producto_id is not None:
            condiciones.append(MovimientoInventario.producto_id == producto_id)
        if tipo_movimiento:
            condiciones.append(
                MovimientoInventario.tipo_movimiento == tipo_movimiento
            )

        consulta = select(MovimientoInventario)
        consulta_conteo = select(func.count(MovimientoInventario.id))
        if condiciones:
            consulta = consulta.where(*condiciones)
            consulta_conteo = consulta_conteo.where(*condiciones)

        total = int(self.bd.scalar(consulta_conteo) or 0)
        elementos = list(
            self.bd.scalars(
                consulta.order_by(MovimientoInventario.creado_en.desc())
                .offset((pagina - 1) * tamano_pagina)
                .limit(tamano_pagina)
            ).all()
        )
        return elementos, total
