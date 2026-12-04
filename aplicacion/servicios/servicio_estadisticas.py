from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from aplicacion.esquemas.estadisticas import (
    ProductoMasVendido,
    RentabilidadProducto,
    ResumenIngresos,
    ResumenPanel,
    VentasDia,
)
from aplicacion.repositorios.repositorio_estadisticas import RepositorioEstadisticas
from aplicacion.repositorios.repositorio_productos import RepositorioProductos
from aplicacion.utilidades.fechas import hoy_negocio


class ServicioEstadisticas:
    def __init__(self, bd: Session) -> None:
        self.bd = bd
        self.estadisticas = RepositorioEstadisticas(bd)
        self.productos = RepositorioProductos(bd)

    def resumen(
        self, fecha_desde: date | None, fecha_hasta: date | None
    ) -> ResumenIngresos:
        datos = self.estadisticas.resumen_ingresos(fecha_desde, fecha_hasta)
        ingresos = float(datos["ingresos"])
        cantidad_ventas = datos["cantidad_ventas"]
        return ResumenIngresos(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            ingresos_totales=round(ingresos, 2),
            utilidad_estimada=float(datos["utilidad_estimada"]),
            productos_sin_costo=datos["productos_sin_costo"],
            cantidad_ventas=cantidad_ventas,
            ventas_sin_cliente=datos["ventas_sin_cliente"],
            productos_vendidos=datos["productos_vendidos"],
            venta_promedio=round(ingresos / cantidad_ventas, 2) if cantidad_ventas else 0.0,
            clientes_nuevas=datos["clientes_nuevas"],
        )

    def productos_mas_vendidos(
        self,
        *,
        limite: int = 5,
        fecha_desde: date | None = None,
        fecha_hasta: date | None = None,
    ) -> list[ProductoMasVendido]:
        return [
            ProductoMasVendido(
                producto_id=fila[0], nombre=fila[1], unidades=fila[2], ingresos=float(fila[3])
            )
            for fila in self.estadisticas.productos_mas_vendidos(
                limite=limite, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
            )
        ]

    def ventas_por_dia(
        self, fecha_desde: date | None, fecha_hasta: date | None
    ) -> list[VentasDia]:
        """Serie diaria continua (días sin ventas en cero) para graficar."""
        hasta = fecha_hasta or hoy_negocio()
        desde = fecha_desde or (hasta - timedelta(days=29))
        filas = {
            dia: (cantidad, total)
            for dia, cantidad, total in self.estadisticas.ventas_por_dia(desde, hasta)
        }
        serie: list[VentasDia] = []
        dia = desde
        while dia <= hasta and len(serie) < 370:
            cantidad, total = filas.get(dia, (0, Decimal("0")))
            serie.append(VentasDia(fecha=dia, cantidad_ventas=cantidad, ingresos=float(total)))
            dia += timedelta(days=1)
        return serie

    def rentabilidad_productos(
        self, *, solo_habilitados: bool = False
    ) -> list[RentabilidadProducto]:
        productos = self.productos.listar_para_rentabilidad(solo_habilitados=solo_habilitados)
        resultado: list[RentabilidadProducto] = []
        for producto in productos:
            utilidad_unitaria = float(
                (producto.precio or Decimal("0")) - (producto.costo or Decimal("0"))
            )
            existencia = producto.existencia
            resultado.append(
                RentabilidadProducto(
                    producto_id=producto.id,
                    nombre=producto.nombre,
                    categoria=producto.categoria.nombre,
                    costo=float(producto.costo),
                    precio=float(producto.precio),
                    utilidad_unitaria=round(utilidad_unitaria, 2),
                    margen_porcentaje=producto.margen_utilidad,
                    existencia=existencia,
                    utilidad_potencial=round(utilidad_unitaria * existencia, 2),
                    habilitado=producto.habilitado,
                )
            )
        return resultado

    def panel(
        self, fecha_desde: date | None, fecha_hasta: date | None
    ) -> ResumenPanel:
        return ResumenPanel(
            resumen=self.resumen(fecha_desde, fecha_hasta),
            productos_mas_vendidos=self.productos_mas_vendidos(
                limite=5, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
            ),
            ventas_por_dia=self.ventas_por_dia(fecha_desde, fecha_hasta),
            cantidad_bajo_inventario=self.estadisticas.contar_bajo_inventario(),
            cantidad_productos_habilitados=self.estadisticas.contar_productos_habilitados(),
            cantidad_productos_agotados=self.estadisticas.contar_productos_agotados(),
        )
