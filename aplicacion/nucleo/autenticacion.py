"""Dependencias de autenticación y protección CSRF del panel administrativo."""

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from aplicacion.modelos.seguridad import Administrador, SesionAdministrador
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.nucleo.excepciones import ErrorAccesoDenegado, ErrorAutenticacion
from aplicacion.nucleo.seguridad import ahora_utc, huella_token, sin_zona, tokens_iguales

COOKIE_SESION = "anliss_sesion"
COOKIE_CSRF = "anliss_csrf"
ENCABEZADO_CSRF = "x-csrf-token"
METODOS_CON_CSRF = {"POST", "PUT", "PATCH", "DELETE"}


def verificar_csrf(request: Request) -> None:
    """Comprueba el patrón double-submit cookie para solicitudes que cambian estado."""
    cookie = request.cookies.get(COOKIE_CSRF)
    cabecera = request.headers.get(ENCABEZADO_CSRF)
    if not tokens_iguales(cookie, cabecera):
        raise ErrorAccesoDenegado(
            "La solicitud no incluyó una protección CSRF válida."
        )


def administrador_autenticado(
    request: Request, bd: Session = Depends(obtener_bd)
) -> Administrador:
    """Exige una sesión activa y no expirada para cualquier operación privada."""
    token = request.cookies.get(COOKIE_SESION)
    if not token:
        raise ErrorAutenticacion("Debes iniciar sesión para continuar.")

    sesion = bd.scalar(
        select(SesionAdministrador).where(
            SesionAdministrador.huella_token == huella_token(token)
        )
    )
    if (
        sesion is None
        or not sesion.activa
        or sesion.cerrada_en is not None
        or sin_zona(sesion.expira_en) <= ahora_utc()
    ):
        raise ErrorAutenticacion("La sesión no es válida o ha expirado.")

    administrador = bd.get(Administrador, sesion.administrador_id)
    if administrador is None or not administrador.activo:
        raise ErrorAutenticacion("La cuenta administrativa no está disponible.")

    if request.method in METODOS_CON_CSRF:
        verificar_csrf(request)

    request.state.administrador = administrador
    request.state.sesion = sesion
    return administrador
