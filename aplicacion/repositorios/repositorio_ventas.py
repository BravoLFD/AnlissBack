from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from aplicacion.modelos.catalogo import Cliente, Venta
from aplicacion.utilidades.fechas import limites_rango_fechas


class RepositorioVentas:
    def __init__(self, bd: Session) -> None:
        self.bd = bd

    @staticmethod
    def _opciones_carga():
        return (selectinload(Venta.detalles), selectinload(Venta.cliente))

    def obtener(self, venta_id: int) -> Venta | None:
        return self.bd.scalar(
            select(Venta).options(*self._opciones_carga()).where(Venta.id == venta_id)
        )

    def obtener_por_codigo(self, codigo: str) -> Venta | None:
        return self.bd.scalar(select(Venta).where(Venta.codigo_pedido == codigo.upper()))

    def obtener_para_actualizar(self, venta_id: int) -> Venta | None:
        """Bloquea la cabecera de la venta antes de cambiar su estado."""
        return self.bd.scalar(
            select(Venta)
            .options(*self._opciones_carga())
            .where(Venta.id == venta_id)
            .with_for_update(of=Venta)
        )

    def listar(
        self,
        *,
        fecha_desde=None,
        fecha_hasta=None,
        busqueda: str | None = None,
        estado: str | None = None,
        sin_cliente: bool | None = None,
        cliente_id: int | None = None,
        pagina: int = 1,
        tamano_pagina: int = 20,
        orden: str = "recientes",
    ) -> tuple[list[Venta], int]:
        inicio, fin = limites_rango_fechas(fecha_desde, fecha_hasta)
        condiciones = []
        if estado is not None:
            condiciones.append(Venta.estado == estado)
        if inicio is not None:
            condiciones.append(Venta.creado_en >= inicio)
        if fin is not None:
            condiciones.append(Venta.creado_en < fin)
        if sin_cliente is True:
            condiciones.append(Venta.cliente_id.is_(None))
        elif sin_cliente is False:
            condiciones.append(Venta.cliente_id.is_not(None))
        if cliente_id is not None:
            condiciones.append(Venta.cliente_id == cliente_id)
        if busqueda:
            patron = f"%{busqueda.strip()}%"
            condiciones.append(
                or_(
                    Cliente.nombre.ilike(patron),
                    Cliente.telefono.ilike(patron),
                    Venta.codigo_pedido.ilike(patron),
                )
            )

        consulta = select(Venta).outerjoin(Cliente, Venta.cliente_id == Cliente.id)
        consulta_conteo = select(func.count(Venta.id)).outerjoin(
            Cliente, Venta.cliente_id == Cliente.id
        )
        if condiciones:
            consulta = consulta.where(*condiciones)
            consulta_conteo = consulta_conteo.where(*condiciones)

        total = int(self.bd.scalar(consulta_conteo) or 0)
        elementos = list(
            self.bd.scalars(
                consulta.options(*self._opciones_carga())
                .order_by(*self._criterio_orden(orden))
                .offset((pagina - 1) * tamano_pagina)
                .limit(tamano_pagina)
            ).all()
        )
        return elementos, total

    @staticmethod
    def _criterio_orden(orden: str):
        if orden == "antiguos":
            return Venta.creado_en.asc(), Venta.id.asc()
        if orden == "total_desc":
            return Venta.total.desc(), Venta.id.desc()
        # "recientes" y cualquier valor heredado conservan el orden histórico.
        return Venta.creado_en.desc(), Venta.id.desc()
