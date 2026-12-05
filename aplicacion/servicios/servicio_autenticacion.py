"""Gestión del administrador único, inicio de sesión y cierre de sesiones."""

import logging
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aplicacion.modelos.seguridad import Administrador, SesionAdministrador
from aplicacion.nucleo.base_datos import SesionLocal
from aplicacion.nucleo.configuracion import (
    INTENTOS_ACCESO_MAXIMOS,
    SESION_MINUTOS,
    VENTANA_BLOQUEO_SEGUNDOS,
    configuracion,
)
from aplicacion.nucleo.excepciones import (
    ErrorAutenticacion,
    ErrorDemasiadasSolicitudes,
    ErrorValidacion,
)
from aplicacion.nucleo.seguridad import (
    construir_clave_acceso,
    expiracion_dentro,
    generar_token,
    hashear_contrasena,
    ahora_utc,
    huella_token,
    limitador_accesos,
    limitador_por_usuario,
    requiere_rehash,
    verificar_contrasena,
)

logger = logging.getLogger(__name__)

limitador_accesos.maximo_intentos = INTENTOS_ACCESO_MAXIMOS
limitador_accesos.ventana_segundos = VENTANA_BLOQUEO_SEGUNDOS
limitador_por_usuario.ventana_segundos = VENTANA_BLOQUEO_SEGUNDOS

# Hash de trabajo para igualar el coste de cómputo cuando el usuario no existe.
HASH_SIMULADO = hashear_contrasena(generar_token(24))


@dataclass(frozen=True)
class SesionCreada:
    token: str
    csrf: str
    expira_en: object


def inicializar_administrador() -> None:
    """Crea el administrador inicial solo si no existe; nunca sobrescribe su clave."""
    usuario = (configuracion.ADMIN_INICIAL_USUARIO or "admin").strip()
    contrasena = configuracion.ADMIN_INICIAL_CONTRASENA
    if not contrasena:
        logger.warning(
            "No se inicializó el administrador: falta ADMIN_INICIAL_CONTRASENA."
        )
        return

    with SesionLocal() as bd:
        existente = bd.scalar(
            select(Administrador).where(
                func.lower(Administrador.usuario) == usuario.lower()
            )
        )
        if existente is not None:
            return
        bd.add(
            Administrador(
                usuario=usuario,
                contrasena_hash=hashear_contrasena(contrasena),
                activo=True,
            )
        )
        bd.commit()
        logger.info("Administrador inicial creado correctamente.")


class ServicioAutenticacion:
    def __init__(self, bd: Session) -> None:
        self.bd = bd

    def iniciar_sesion(
        self, usuario: str, contrasena: str, direccion_ip: str | None
    ) -> SesionCreada:
        usuario_limpio = usuario.strip()
        clave_acceso = construir_clave_acceso(usuario_limpio, direccion_ip)
        clave_usuario = usuario_limpio.lower()
        if not limitador_accesos.puede_intentar(
            clave_acceso
        ) or not limitador_por_usuario.puede_intentar(clave_usuario):
            raise ErrorDemasiadasSolicitudes(
                "Demasiados intentos fallidos. Espera unos minutos e inténtalo de nuevo."
            )

        administrador = self.bd.scalar(
            select(Administrador).where(
                func.lower(Administrador.usuario) == usuario_limpio.lower()
            )
        )
        hash_a_verificar = (
            administrador.contrasena_hash
            if administrador is not None and administrador.activo
            else HASH_SIMULADO
        )
        credenciales_validas = verificar_contrasena(contrasena, hash_a_verificar)

        if administrador is None or not administrador.activo or not credenciales_validas:
            limitador_accesos.registrar_fallo(clave_acceso)
            limitador_por_usuario.registrar_fallo(clave_usuario)
            # Mensaje indistinto para no revelar si el usuario existe.
            raise ErrorAutenticacion("Credenciales incorrectas.")

        limitador_accesos.reiniciar(clave_acceso)
        limitador_por_usuario.reiniciar(clave_usuario)
        if requiere_rehash(administrador.contrasena_hash):
            administrador.contrasena_hash = hashear_contrasena(contrasena)
        token = generar_token()
        csrf = generar_token(24)
        expira_en = expiracion_dentro(SESION_MINUTOS)
        self.bd.add(
            SesionAdministrador(
                administrador_id=administrador.id,
                huella_token=huella_token(token),
                huella_csrf=huella_token(csrf),
                expira_en=expira_en,
                activa=True,
            )
        )
        self.bd.commit()
        return SesionCreada(token=token, csrf=csrf, expira_en=expira_en)

    def cerrar_sesion(self, sesion: SesionAdministrador) -> None:
        sesion.activa = False
        sesion.cerrada_en = ahora_utc()
        self.bd.commit()

    def cambiar_contrasena(
        self, administrador: Administrador, actual: str, nueva: str
    ) -> None:
        if len(nueva) < 12:
            raise ErrorValidacion(
                "La nueva contraseña debe tener al menos 12 caracteres."
            )
        if not verificar_contrasena(actual, administrador.contrasena_hash):
            raise ErrorAutenticacion("La contraseña actual no es correcta.")
        administrador.contrasena_hash = hashear_contrasena(nueva)
        sesiones = self.bd.scalars(
            select(SesionAdministrador).where(
                SesionAdministrador.administrador_id == administrador.id,
                SesionAdministrador.activa.is_(True),
            )
        ).all()
        for sesion in sesiones:
            sesion.activa = False
            sesion.cerrada_en = ahora_utc()
        self.bd.commit()
