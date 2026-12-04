from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from aplicacion.esquemas.publicacion import EstadoPublicacion, ResultadoPublicacion
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_publicacion import ServicioPublicacion

router = APIRouter(prefix="/publicacion", tags=["Publicación del catálogo"])


@router.get("/estado", response_model=EstadoPublicacion)
def estado_publicacion(bd: Session = Depends(obtener_bd)):
    """Indica si hay cambios en productos que la tienda todavía no muestra."""
    return ServicioPublicacion(bd).estado()


@router.get("/vista-previa", response_model=list[dict[str, Any]])
def vista_previa(bd: Session = Depends(obtener_bd)):
    """Los productos tal como quedarían en la tienda."""
    return ServicioPublicacion(bd).vista_previa()


@router.post("", response_model=ResultadoPublicacion)
def publicar(bd: Session = Depends(obtener_bd)):
    """Genera js/products.js y lo publica en el repositorio de la tienda."""
    return ServicioPublicacion(bd).publicar()
