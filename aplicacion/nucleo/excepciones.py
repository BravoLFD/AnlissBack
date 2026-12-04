from typing import Any


class ErrorAplicacion(Exception):
    """Excepción base para errores esperados de la aplicación."""

    estado_http = 400
    codigo = "error_aplicacion"

    def __init__(
        self,
        detalle: str,
        *,
        estado_http: int | None = None,
        codigo: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detalle)
        self.detalle = detalle
        if estado_http is not None:
            self.estado_http = estado_http
        if codigo is not None:
            self.codigo = codigo
        self.extra = extra or {}


class ErrorNoEncontrado(ErrorAplicacion):
    estado_http = 404
    codigo = "no_encontrado"


class ErrorConflicto(ErrorAplicacion):
    estado_http = 409
    codigo = "conflicto"


class ErrorValidacion(ErrorAplicacion):
    estado_http = 422
    codigo = "error_validacion"


class ErrorAutenticacion(ErrorAplicacion):
    estado_http = 401
    codigo = "autenticacion_requerida"


class ErrorAccesoDenegado(ErrorAplicacion):
    estado_http = 403
    codigo = "acceso_denegado"


class ErrorDemasiadasSolicitudes(ErrorAplicacion):
    estado_http = 429
    codigo = "demasiados_intentos"


class ErrorServicioExterno(ErrorAplicacion):
    estado_http = 503
    codigo = "servicio_externo_no_disponible"


class ErrorArchivoMultimedia(ErrorAplicacion):
    estado_http = 400
    codigo = "archivo_invalido"
