from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.nucleo.configuracion import NOMBRE_APLICACION, VERSION_APLICACION, configuracion

router = APIRouter(tags=["Salud"])


@router.get("/health")
def verificar_salud(bd: Session = Depends(obtener_bd)) -> dict:
    """Comprueba que la API responde y que la base de datos es accesible."""
    try:
        bd.execute(text("SELECT 1"))
        estado_bd = "ok"
    except Exception:
        estado_bd = "error"

    return {
        "estado": "ok" if estado_bd == "ok" else "degradado",
        "aplicacion": NOMBRE_APLICACION,
        "version": VERSION_APLICACION,
        "entorno": configuracion.entorno,
        "base_datos": estado_bd,
        "cloudinary_configurado": configuracion.cloudinary_configurado,
        "publicacion_configurada": configuracion.github_configurado,
    }
