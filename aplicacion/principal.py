import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from aplicacion.api.salud import router as salud_router
from aplicacion.api.v1.enrutador import api_router
from aplicacion.nucleo.configuracion import (
    NOMBRE_APLICACION,
    PREFIJO_API_V1,
    VERSION_APLICACION,
    configuracion,
)
from aplicacion.nucleo.excepciones import ErrorAplicacion
from aplicacion.servicios.servicio_autenticacion import inicializar_administrador

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def ciclo_vida(_app: FastAPI) -> AsyncIterator[None]:
    """Inicializa el administrador una sola vez al arrancar el servicio."""
    if configuracion.CLOUDINARY_URL.strip() and not configuracion.cloudinary_configurado:
        # Sin mostrar el valor: solo el motivo, para diagnosticar desde los logs.
        logger.warning(
            "CLOUDINARY_URL no tiene el formato cloudinary://<clave>:<secreto>@<nube>; "
            "la subida de fotos queda deshabilitada."
        )
    try:
        inicializar_administrador()
    except Exception:
        # La aplicación sigue levantando para permitir diagnosticar la BD;
        # el acceso administrativo quedará deshabilitado hasta corregirlo.
        logger.exception("No se pudo inicializar el administrador.")
    yield


URL_DOCUMENTACION = None if configuracion.es_produccion else "/docs"

app = FastAPI(
    title=NOMBRE_APLICACION,
    version=VERSION_APLICACION,
    description=(
        "API del panel de Anliss. Gestiona productos, inventario, ventas, "
        "clientas, estadísticas, imágenes en Cloudinary y la publicación del "
        "catálogo estático de la tienda."
    ),
    lifespan=ciclo_vida,
    docs_url=URL_DOCUMENTACION,
    redoc_url=URL_DOCUMENTACION,
    openapi_url="/openapi.json" if not configuracion.es_produccion else None,
)

app.add_middleware(GZipMiddleware, minimum_size=1000)


# Cabeceras de seguridad en todas las respuestas de la API (solo devuelve JSON):
# - nosniff: el navegador no adivina tipos de contenido.
# - DENY + frame-ancestors 'none': la API no se puede incrustar (clickjacking).
# - no-referrer: no se filtran URLs internas.
# - Solo en producción: HSTS (HTTPS en Render) y una CSP que no permite cargar
#   nada; en local se omite para que /docs (Swagger) siga funcionando.
CABECERAS_SEGURIDAD = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "cross-origin",
}


@app.middleware("http")
async def agregar_cabeceras_seguridad(request: Request, call_next):
    respuesta = await call_next(request)
    for nombre, valor in CABECERAS_SEGURIDAD.items():
        respuesta.headers.setdefault(nombre, valor)
    if configuracion.es_produccion:
        respuesta.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
        respuesta.headers.setdefault(
            "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
        )
    return respuesta


@app.middleware("http")
async def responder_error_no_controlado(request: Request, call_next):
    """Devuelve JSON ante errores no controlados sin salir del alcance de CORS."""
    try:
        return await call_next(request)
    except Exception:
        logger.exception(
            "Error no controlado al procesar %s %s", request.method, request.url.path
        )
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Ocurrió un error interno inesperado.",
                "code": "error_interno",
            },
        )


# CORS se añade al final: al ser el middleware externo, envuelve a GZip, a este
# manejador de errores y a los exception handlers registrados abajo. Así todas
# las respuestas, incluidos los errores, llevan los encabezados CORS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=configuracion.origenes_cors,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "X-CSRF-Token"],
    # El panel lee el nombre del archivo en las descargas de Excel.
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(ErrorAplicacion)
async def manejar_error_aplicacion(
    _solicitud: Request, error: ErrorAplicacion
) -> JSONResponse:
    contenido = {"detail": error.detalle, "code": error.codigo}
    contenido.update(error.extra)
    return JSONResponse(status_code=error.estado_http, content=contenido)


@app.exception_handler(RequestValidationError)
async def manejar_error_validacion(
    _solicitud: Request, error: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Datos inválidos. Revisa los campos enviados.",
            "code": "error_validacion",
            "errors": jsonable_encoder(error.errors()),
        },
    )


@app.exception_handler(SQLAlchemyError)
async def manejar_error_base_datos(
    _solicitud: Request, error: SQLAlchemyError
) -> JSONResponse:
    logger.exception("Error de base de datos", exc_info=error)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Ocurrió un error al acceder a la base de datos.",
            "code": "error_base_datos",
        },
    )


app.include_router(salud_router)
app.include_router(api_router, prefix=PREFIJO_API_V1)


@app.get("/", tags=["Raíz"])
def raiz() -> dict:
    return {
        "nombre": NOMBRE_APLICACION,
        "version": VERSION_APLICACION,
        "entorno": configuracion.entorno,
        "documentacion": URL_DOCUMENTACION,
        "api": PREFIJO_API_V1,
        "salud": "/health",
    }
