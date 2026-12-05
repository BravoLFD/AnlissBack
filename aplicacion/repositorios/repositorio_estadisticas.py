from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aplicacion.modelos.catalogo import (
    Cliente,
    DetalleVenta,
    Inventario,
    Producto,
    Venta,
)
from aplicacion.modelos.enumeraciones import ESTADOS_CON_STOCK
from aplicacion.utilidades.fechas import ZONA_NEGOCIO, limites_rango_fechas


def _decimal(valor) -> Decimal:
    if valor is None:
        return Decimal("0")
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor))


class RepositorioEstadisticas:
    def __init__(self, bd: Session) -> None:
        self.bd = bd

    @staticmethod
    def _condiciones_ventas(fecha_desde: date | None, fecha_hasta: date | None) -> list:
        inicio, fin = limites_rango_fechas(fecha_desde, fecha_hasta)
        # Solo cuentan los pedidos confirmados o enviados: los pendientes aún no
        # se pagan y los cancelados devolvieron su stock.
        condiciones = [Venta.estado.in_(ESTADOS_CON_STOCK)]
        if inicio is not None:
            condiciones.append(Venta.creado_en >= inicio)
        if fin is not None:
            condiciones.append(Venta.creado_en < fin)
        return condiciones

    def resumen_ingresos(
        self, fecha_desde: date | None, fecha_hasta: date | None
    ) -> dict:
        condiciones = self._condiciones_ventas(fecha_desde, fecha_hasta)

        ingresos, cantidad_ventas = self.bd.execute(
            select(func.coalesce(func.sum(Venta.total), 0), func.count(Venta.id)).where(
                *condiciones
            )
        ).one()

        ventas_sin_cliente = self.bd.scalar(
            select(func.count(Venta.id)).where(*condiciones, Venta.cliente_id.is_(None))
        )

        productos_vendidos = self.bd.scalar(
            select(func.coalesce(func.sum(DetalleVenta.cantidad), 0))
            .join(Venta, DetalleVenta.venta_id == Venta.id)
            .where(*condiciones)
        )

        # Sin costo registrado no se puede estimar la utilidad: esas unidades se
        # excluyen y se informan aparte para que el panel lo advierta.
        utilidad = self.bd.scalar(
            select(
                func.coalesce(
                    func.sum(
                        (DetalleVenta.precio_unitario - DetalleVenta.costo_unitario)
                        * DetalleVenta.cantidad
                    ),
                    0,
                )
            )
            .join(Venta, DetalleVenta.venta_id == Venta.id)
            .where(*condiciones, DetalleVenta.costo_unitario > 0)
        )

        productos_sin_costo = self.bd.scalar(
            select(func.coalesce(func.sum(DetalleVenta.cantidad), 0))
            .join(Venta, DetalleVenta.venta_id == Venta.id)
            .where(*condiciones, DetalleVenta.costo_unitario <= 0)
        )

        inicio, fin = limites_rango_fechas(fecha_desde, fecha_hasta)
        condiciones_clientes = []
        if inicio is not None:
            condiciones_clientes.append(Cliente.creado_en >= inicio)
        if fin is not None:
            condiciones_clientes.append(Cliente.creado_en < fin)
        clientes_nuevas = self.bd.scalar(
            select(func.count(Cliente.id)).where(*condiciones_clientes)
        )

        return {
            "ingresos": _decimal(ingresos),
            "cantidad_ventas": int(cantidad_ventas or 0),
            "ventas_sin_cliente": int(ventas_sin_cliente or 0),
            "productos_vendidos": int(productos_vendidos or 0),
            "utilidad_estimada": _decimal(utilidad),
            "productos_sin_costo": int(productos_sin_costo or 0),
            "clientes_nuevas": int(clientes_nuevas or 0),
        }

    def productos_mas_vendidos(
        self,
        *,
        limite: int = 5,
        fecha_desde: date | None = None,
        fecha_hasta: date | None = None,
    ) -> list[tuple[int, str, int, Decimal]]:
        condiciones = self._condiciones_ventas(fecha_desde, fecha_hasta)
        unidades = func.sum(DetalleVenta.cantidad)
        ingresos = func.coalesce(func.sum(DetalleVenta.subtotal), 0)
        consulta = (
            select(DetalleVenta.producto_id, Producto.nombre, unidades, ingresos)
            .join(Venta, DetalleVenta.venta_id == Venta.id)
            .join(Producto, DetalleVenta.producto_id == Producto.id)
            .where(*condiciones)
            .group_by(DetalleVenta.producto_id, Producto.nombre)
            .order_by(unidades.desc(), ingresos.desc(), Producto.nombre.asc())
            .limit(limite)
        )
        return [
            (fila[0], fila[1], int(fila[2] or 0), _decimal(fila[3]))
            for fila in self.bd.execute(consulta).all()
        ]

    def ventas_por_dia(
        self, fecha_desde: date | None, fecha_hasta: date | None
    ) -> list[tuple[date, int, Decimal]]:
        """Agrupa en Python para respetar la zona del negocio en SQLite y Postgres."""
        condiciones = self._condiciones_ventas(fecha_desde, fecha_hasta)
        filas = self.bd.execute(
            select(Venta.creado_en, Venta.total).where(*condiciones)
        ).all()
        dias: dict[date, list] = defaultdict(lambda: [0, Decimal("0")])
        for creado_en, total in filas:
            if creado_en.tzinfo is None:
                from datetime import timezone

                creado_en = creado_en.replace(tzinfo=timezone.utc)
            dia = creado_en.astimezone(ZONA_NEGOCIO).date()
            dias[dia][0] += 1
            dias[dia][1] += _decimal(total)
        return [(dia, valores[0], valores[1]) for dia, valores in sorted(dias.items())]

    def contar_productos_habilitados(self) -> int:
        return int(
            self.bd.scalar(
                select(func.count(Producto.id)).where(Producto.habilitado.is_(True))
            )
            or 0
        )

    def contar_productos_agotados(self) -> int:
        return int(
            self.bd.scalar(
                select(func.count(Producto.id))
                .join(Inventario, Inventario.producto_id == Producto.id)
                .where(Producto.habilitado.is_(True), Inventario.cantidad <= 0)
            )
            or 0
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
