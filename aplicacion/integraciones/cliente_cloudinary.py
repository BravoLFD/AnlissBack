import logging
from typing import Any, BinaryIO

import cloudinary
import cloudinary.exceptions
import cloudinary.uploader

from aplicacion.nucleo.configuracion import configuracion
from aplicacion.nucleo.excepciones import (
    ErrorArchivoMultimedia,
    ErrorServicioExterno,
)

logger = logging.getLogger(__name__)

CARPETAS_PERMITIDAS = {
    "productos",
    "general",
}

# La aplicación nombra los tipos en español ("imagen", "video"), pero la
# Upload API de Cloudinary solo acepta "image", "video", "raw" o "auto" como
# `resource_type`. El SDK construye la URL con ese valor
# (`/v1_1/<nube>/<resource_type>/upload`), así que enviar "imagen" producía una
# URL inexistente, Cloudinary rechazaba la petición y la API respondía 503.
TIPOS_CLOUDINARY = {
    "imagen": "image",
    "image": "image",
    "video": "video",
}


def tipo_cloudinary(tipo_recurso: str) -> str:
    """Traduce el tipo interno al `resource_type` que espera Cloudinary."""
    try:
        return TIPOS_CLOUDINARY[(tipo_recurso or "").strip().lower()]
    except KeyError as exc:
        raise ErrorArchivoMultimedia(
            "El tipo de recurso debe ser 'imagen' o 'video'."
        ) from exc


def _describir_fallo(exc: Exception) -> str:
    """Resumen apto para el log: clase y mensaje recortado, sin credenciales.

    Los mensajes de Cloudinary no incluyen la clave ni el secreto, pero se
    recortan para no volcar respuestas completas en el registro.
    """
    mensaje = str(exc).replace(configuracion.CLOUDINARY_SECRETO_API or "\0", "***")
    return f"{type(exc).__name__}: {mensaje[:300]}"


class ClienteCloudinary:
    """Envoltorio mínimo del SDK de Cloudinary.

    Las credenciales se leen exclusivamente de variables de entorno del
    backend. Si no están configuradas, las cargas responden 503 en lugar de
    simular un almacenamiento inexistente.
    """

    def __init__(self) -> None:
        self.configurado = configuracion.cloudinary_configurado
        if self.configurado:
            cloudinary.config(
                cloud_name=configuracion.CLOUDINARY_NOMBRE_NUBE.strip(),
                api_key=configuracion.CLOUDINARY_CLAVE_API.strip(),
                api_secret=configuracion.CLOUDINARY_SECRETO_API.strip(),
                secure=True,
            )

    @staticmethod
    def resolver_carpeta(carpeta: str | None) -> str:
        limpia = (carpeta or "general").strip().lower()
        if limpia not in CARPETAS_PERMITIDAS:
            limpia = "general"
        base = configuracion.CARPETA_CLOUDINARY.strip().strip("/")
        return f"{base}/{limpia}" if base else limpia

    def subir(
        self,
        archivo: BinaryIO,
        *,
        tipo_recurso: str,
        carpeta: str | None,
        nombre_archivo: str | None = None,
    ) -> dict[str, Any]:
        if not self.configurado:
            logger.error(
                "Carga rechazada: faltan CLOUDINARY_NOMBRE_NUBE, "
                "CLOUDINARY_CLAVE_API o CLOUDINARY_SECRETO_API en el entorno."
            )
            raise ErrorServicioExterno(
                "El servicio de imágenes no está configurado en el servidor. "
                "Avisa al responsable técnico para que revise la configuración."
            )
        opciones = {
            "resource_type": tipo_cloudinary(tipo_recurso),
            "folder": self.resolver_carpeta(carpeta),
            "use_filename": True,
            "unique_filename": True,
            "overwrite": False,
        }
        if nombre_archivo:
            opciones["filename"] = nombre_archivo
        try:
            # `upload_large` envía el archivo por partes (20 MB por defecto en
            # el SDK). Es el mecanismo que Cloudinary exige para superar el
            # límite de 100 MB de una sola petición de la Upload API. El tamaño
            # de cada parte es un detalle de transporte, no un límite de negocio.
            resultado = cloudinary.uploader.upload_large(archivo, **opciones)
        except cloudinary.exceptions.AuthorizationRequired as exc:
            logger.error("Cloudinary rechazó las credenciales: %s", _describir_fallo(exc))
            raise ErrorServicioExterno(
                "El servicio de imágenes rechazó las credenciales del servidor. "
                "Avisa al responsable técnico."
            ) from exc
        except cloudinary.exceptions.BadRequest as exc:
            logger.warning("Cloudinary rechazó el archivo: %s", _describir_fallo(exc))
            raise ErrorArchivoMultimedia(
                "El servicio de imágenes rechazó el archivo. Comprueba que no "
                "esté dañado y que el formato sea compatible."
            ) from exc
        except Exception as exc:  # pragma: no cover - depende del servicio externo
            logger.error("Falló la carga a Cloudinary: %s", _describir_fallo(exc))
            raise ErrorServicioExterno(
                "No fue posible subir el archivo en este momento. "
                "Inténtalo de nuevo en unos minutos."
            ) from exc
        if not isinstance(resultado, dict) or not resultado.get("secure_url"):
            logger.error("Cloudinary respondió sin URL segura para la carga.")
            raise ErrorServicioExterno(
                "El servicio de imágenes no confirmó la carga. Inténtalo de nuevo."
            )
        return resultado

    def eliminar(self, identificador_publico: str, tipo_recurso: str) -> None:
        if not self.configurado:
            raise ErrorServicioExterno("El servicio de imágenes no está configurado.")
        try:
            cloudinary.uploader.destroy(
                identificador_publico, resource_type=tipo_cloudinary(tipo_recurso)
            )
        except Exception as exc:  # pragma: no cover - depende del servicio externo
            logger.error(
                "Falló la eliminación en Cloudinary de %s: %s",
                identificador_publico,
                _describir_fallo(exc),
            )
            raise ErrorServicioExterno(
                "No fue posible eliminar el archivo del servicio de imágenes."
            ) from exc


cliente_cloudinary = ClienteCloudinary()
