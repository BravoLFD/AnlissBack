"""Endpoints públicos y privados de autenticación del administrador único."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from aplicacion.modelos.seguridad import Administrador, SesionAdministrador
from aplicacion.nucleo.autenticacion import (
    COOKIE_CSRF,
    COOKIE_SESION,
    administrador_autenticado,
    verificar_csrf,
)
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.nucleo.configuracion import SESION_MINUTOS, configuracion
from aplicacion.nucleo.seguridad import ahora_utc, generar_token, huella_token, sin_zona
from aplicacion.servicios.servicio_autenticacion import ServicioAutenticacion

router = APIRouter(prefix="/autenticacion", tags=["Autenticación"])


class CredencialesAcceso(BaseModel):
    usuario: str = Field(min_length=1, max_length=80)
    contrasena: str = Field(min_length=1, max_length=200)


class CambiarContrasena(BaseModel):
    contrasena_actual: str = Field(min_length=1, max_length=200)
    contrasena_nueva: str = Field(min_length=12, max_length=200)


def _maximo_cookie() -> int:
    return SESION_MINUTOS * 60


def _atributos_cookie() -> dict[str, object]:
    return {
        "path": "/",
        "secure": configuracion.cookies_seguras,
        "samesite": configuracion.samesite_cookie,
    }


def _establecer_cookies(
    respuesta: JSONResponse, token: str, csrf: str, max_age: int
) -> None:
    atributos = _atributos_cookie()
    respuesta.set_cookie(
        COOKIE_SESION,
        token,
        max_age=max_age,
        httponly=True,
        **atributos,
    )
    respuesta.set_cookie(
        COOKIE_CSRF,
        csrf,
        max_age=max_age,
        httponly=False,
        **atributos,
    )


def _limpiar_cookies(respuesta: JSONResponse) -> None:
    atributos = _atributos_cookie()
    respuesta.delete_cookie(COOKIE_SESION, **atributos)
    respuesta.delete_cookie(COOKIE_CSRF, **atributos)


def _sesion_activa(bd: Session, token: str | None) -> SesionAdministrador | None:
    if not token:
        return None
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
        return None
    return sesion


@router.get("/estado")
def estado_sesion(request: Request, bd: Session = Depends(obtener_bd)):
    """Entrega el token CSRF visible e informa si existe una sesión válida."""
    csrf = request.cookies.get(COOKIE_CSRF) or generar_token(24)
    sesion = _sesion_activa(bd, request.cookies.get(COOKIE_SESION))
    administrador = None
    if sesion is not None:
        administrador = bd.get(Administrador, sesion.administrador_id)
    respuesta = JSONResponse(
        content={
            "autenticado": sesion is not None and administrador is not None,
            "usuario": administrador.usuario if administrador else None,
            "csrf": csrf,
            "expira_en": (
                sin_zona(sesion.expira_en).isoformat() if sesion is not None else None
            ),
        }
    )
    if request.cookies.get(COOKIE_CSRF) != csrf:
        respuesta.set_cookie(
            COOKIE_CSRF,
            csrf,
            max_age=_maximo_cookie(),
            httponly=False,
            **_atributos_cookie(),
        )
    return respuesta


@router.post("/ingresar")
def ingresar(
    datos: CredencialesAcceso, request: Request, bd: Session = Depends(obtener_bd)
):
    verificar_csrf(request)
    sesion = ServicioAutenticacion(bd).iniciar_sesion(
        datos.usuario.strip(),
        datos.contrasena,
        request.client.host if request.client else None,
    )
    respuesta = JSONResponse(
        content={
            "autenticado": True,
            "usuario": datos.usuario.strip(),
            "csrf": sesion.csrf,
            "expira_en": sin_zona(sesion.expira_en).isoformat(),
        }
    )
    _establecer_cookies(respuesta, sesion.token, sesion.csrf, _maximo_cookie())
    return respuesta


@router.post("/salir")
def salir(
    request: Request,
    bd: Session = Depends(obtener_bd),
    administrador: Administrador = Depends(administrador_autenticado),
):
    del administrador
    ServicioAutenticacion(bd).cerrar_sesion(request.state.sesion)
    csrf = generar_token(24)
    respuesta = JSONResponse(content={"sesion_cerrada": True, "csrf": csrf})
    _limpiar_cookies(respuesta)
    # Se entrega un token CSRF nuevo para que el siguiente inicio de sesión no
    # dependa de un estado anterior o de una cookie eliminada con retraso.
    respuesta.set_cookie(
        COOKIE_CSRF,
        csrf,
        max_age=_maximo_cookie(),
        httponly=False,
        **_atributos_cookie(),
    )
    return respuesta


@router.post("/cambiar-contrasena")
def cambiar_contrasena(
    datos: CambiarContrasena,
    bd: Session = Depends(obtener_bd),
    administrador: Administrador = Depends(administrador_autenticado),
):
    ServicioAutenticacion(bd).cambiar_contrasena(
        administrador, datos.contrasena_actual, datos.contrasena_nueva
    )
    respuesta = JSONResponse(content={"contrasena_actualizada": True})
    _limpiar_cookies(respuesta)
    return respuesta
