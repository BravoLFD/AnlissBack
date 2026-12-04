from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from aplicacion.esquemas.estadisticas import (
    ProductoMasVendido,
    RentabilidadProducto,
    ResumenIngresos,
    ResumenPanel,
)
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_estadisticas import ServicioEstadisticas

router = APIRouter(prefix="/estadisticas", tags=["Estadísticas"])


@router.get("/resumen", response_model=ResumenIngresos)
def resumen_ingresos(
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    bd: Session = Depends(obtener_bd),
):
    """Resumen de ventas, ingresos y utilidad estimada."""
    return ServicioEstadisticas(bd).resumen(fecha_desde, fecha_hasta)


@router.get("/mas-vendidos", response_model=list[ProductoMasVendido])
def productos_mas_vendidos(
    limite: int = Query(default=5, ge=1, le=50),
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    bd: Session = Depends(obtener_bd),
):
    return ServicioEstadisticas(bd).productos_mas_vendidos(
        limite=limite, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
    )


@router.get("/rentabilidad", response_model=list[RentabilidadProducto])
def rentabilidad_productos(
    solo_habilitados: bool = False,
    bd: Session = Depends(obtener_bd),
):
    """Utilidad unitaria, margen y utilidad potencial por producto."""
    return ServicioEstadisticas(bd).rentabilidad_productos(solo_habilitados=solo_habilitados)


@router.get("/panel", response_model=ResumenPanel)
def panel_administrativo(
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    bd: Session = Depends(obtener_bd),
):
    return ServicioEstadisticas(bd).panel(fecha_desde, fecha_hasta)
