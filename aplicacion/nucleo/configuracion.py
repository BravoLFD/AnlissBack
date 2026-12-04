import os
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Políticas internas del backend. No se leen del entorno: no se exponen en
# `.env`, `render.yaml` ni en la documentación de instalación.
SESION_MINUTOS = 480
INTENTOS_ACCESO_MAXIMOS = 5
VENTANA_BLOQUEO_SEGUNDOS = 900

_ENTORNOS_PRODUCCION = {"produccion", "production", "prod"}
_ENTORNOS_DESARROLLO = {"desarrollo", "development", "dev", "local", "test", "testing"}
# Señales propias de plataformas de despliegue. Solo se usan como respaldo cuando
# ENTORNO no declara explícitamente el modo; no se asume su presencia.
_SENALES_DESPLIEGUE_PRODUCCION = ("RENDER", "RENDER_SERVICE_ID", "RENDER_EXTERNAL_URL")


def _entorno_explicito() -> str | None:
    valor = os.getenv("ENTORNO")
    if valor is None:
        return None
    valor = valor.strip().lower()
    return valor or None


def detectar_produccion() -> bool:
    """Determina el modo de ejecución de forma segura.

    Prioridad: ENTORNO explícito, luego señales conocidas de despliegue. Si no hay
    señal, se asume desarrollo para no aplicar comportamientos de producción en local.
    """
    entorno = _entorno_explicito()
    if entorno in _ENTORNOS_PRODUCCION:
        return True
    if entorno in _ENTORNOS_DESARROLLO:
        return False
    return any(os.getenv(nombre) for nombre in _SENALES_DESPLIEGUE_PRODUCCION)


class Configuracion(BaseSettings):
    """Configuración de la aplicación leída desde variables de entorno."""

    NOMBRE_APLICACION: str = "API Anliss"
    VERSION_APLICACION: str = "1.0.0"
    ENTORNO: str = "desarrollo"
    DEPURACION: bool = False
    PREFIJO_API_V1: str = "/api/v1"

    # SQLite se usa únicamente como alternativa cómoda para desarrollo local.
    # En producción debe configurarse la cadena de PostgreSQL de Supabase.
    URL_BASE_DATOS: str = "sqlite:///./anliss.db"
    ECO_SQL: bool = False
    RECICLAR_CONEXIONES: int = 300

    ORIGENES_CORS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Administrador único. La contraseña se entrega solo por variable de entorno;
    # nunca tiene un valor por defecto ni se escribe en el repositorio.
    ADMIN_INICIAL_USUARIO: str = "admin"
    ADMIN_INICIAL_CONTRASENA: str = ""

    CLOUDINARY_NOMBRE_NUBE: str = ""
    CLOUDINARY_CLAVE_API: str = ""
    CLOUDINARY_SECRETO_API: str = ""
    CARPETA_CLOUDINARY: str = "anliss"

    # Publicación del catálogo estático: el backend escribe js/products.js en el
    # repositorio de la tienda y Cloudflare Pages lo redespliega.
    GITHUB_TOKEN: str = ""
    GITHUB_REPO: str = "BravoLFD/AnlissEcommerce"
    GITHUB_RAMA: str = "main"
    GITHUB_RUTA_CATALOGO: str = "tienda/js/products.js"
    # Si se define, la publicación escribe en este archivo local en vez de GitHub
    # (útil en desarrollo para ver el resultado en la tienda local).
    RUTA_CATALOGO_LOCAL: str = ""

    model_config = SettingsConfigDict(
        # El .env vive junto al backend, sin importar desde dónde se lance.
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("URL_BASE_DATOS")
    @classmethod
    def normalizar_url_base_datos(cls, valor: str) -> str:
        """Adapta la URL de Supabase al controlador psycopg (versión 3)."""
        valor = valor.strip()
        if valor.startswith("postgres://"):
            valor = valor.replace("postgres://", "postgresql+psycopg://", 1)
        elif valor.startswith("postgresql://"):
            valor = valor.replace("postgresql://", "postgresql+psycopg://", 1)
        return valor

    @property
    def origenes_cors(self) -> list[str]:
        return [origen.strip() for origen in self.ORIGENES_CORS.split(",") if origen.strip()]

    @field_validator("ORIGENES_CORS")
    @classmethod
    def rechazar_origenes_comodin(cls, valor: str) -> str:
        if any(origen.strip() == "*" for origen in valor.split(",")):
            raise ValueError("No se permite el comodín '*' en ORIGENES_CORS.")
        return valor

    @property
    def es_produccion(self) -> bool:
        return detectar_produccion()

    @property
    def cookies_seguras(self) -> bool:
        # En producción las cookies deben ser Secure. En desarrollo local HTTP se
        # permite Secure=False; SameSite=Strict compensa en el mismo sitio.
        return self.es_produccion

    @property
    def samesite_cookie(self) -> str:
        # Cloudflare Pages (panel) y Render (API) son sitios distintos en producción.
        return "none" if self.es_produccion else "strict"

    @property
    def github_configurado(self) -> bool:
        return bool(self.GITHUB_TOKEN.strip() and self.GITHUB_REPO.strip())

    @property
    def cloudinary_configurado(self) -> bool:
        return all(
            [
                self.CLOUDINARY_NOMBRE_NUBE.strip(),
                self.CLOUDINARY_CLAVE_API.strip(),
                self.CLOUDINARY_SECRETO_API.strip(),
            ]
        )


@lru_cache
def obtener_configuracion() -> Configuracion:
    return Configuracion()


configuracion = obtener_configuracion()
