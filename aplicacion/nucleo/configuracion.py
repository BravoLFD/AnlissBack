import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Políticas internas del backend. No se leen del entorno: no se exponen en
# `.env`, `render.yaml` ni en la documentación de instalación.
SESION_MINUTOS = 480
INTENTOS_ACCESO_MAXIMOS = 5
VENTANA_BLOQUEO_SEGUNDOS = 900

# Datos fijos del proyecto. Tampoco son variables de entorno: cambiarlos es un
# cambio de código, no de despliegue.
NOMBRE_APLICACION = "API Anliss"
VERSION_APLICACION = "1.0.0"
PREFIJO_API_V1 = "/api/v1"
RECICLAR_CONEXIONES_SEGUNDOS = 300
CARPETA_CLOUDINARY = "anliss"
GITHUB_REPO = "BravoLFD/Anliss"
GITHUB_RAMA = "main"
GITHUB_RUTA_CATALOGO = "tienda/js/products.js"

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
    """Solo lo que cambia entre entornos o es secreto.

    Producción (Render) necesita cinco variables: URL_BASE_DATOS,
    ADMIN_INICIAL_USUARIO, ADMIN_INICIAL_CONTRASENA, CLOUDINARY_URL y
    GITHUB_TOKEN. ORIGENES_CORS solo hace falta si un navegador llama a la API
    desde otro dominio (el panel pasa por el proxy y no lo necesita). El modo producción se detecta solo en Render; ENTORNO es
    opcional y sirve para forzarlo.
    """

    # SQLite se usa únicamente como alternativa cómoda para desarrollo local.
    # En producción debe configurarse la cadena de PostgreSQL de Supabase.
    URL_BASE_DATOS: str = "sqlite:///./anliss.db"

    ORIGENES_CORS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Administrador único. La contraseña se entrega solo por variable de entorno;
    # nunca tiene un valor por defecto ni se escribe en el repositorio.
    ADMIN_INICIAL_USUARIO: str = "admin"
    ADMIN_INICIAL_CONTRASENA: str = ""

    # Formato de Cloudinary: cloudinary://<clave_api>:<secreto_api>@<nube>
    # (se copia tal cual desde el panel de Cloudinary, «API Environment variable»).
    CLOUDINARY_URL: str = ""

    # Token de grano fino con «Contents: read and write» solo sobre GITHUB_REPO.
    GITHUB_TOKEN: str = ""
    # Solo desarrollo: si se define, «Publicar» escribe este archivo local en
    # vez de hacer un commit en GitHub.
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
    def entorno(self) -> str:
        return "produccion" if self.es_produccion else "desarrollo"

    @property
    def credenciales_cloudinary(self) -> tuple[str, str, str] | None:
        """(nube, clave, secreto) a partir de CLOUDINARY_URL, o None."""
        valor = self.CLOUDINARY_URL.strip().strip("'\"")
        # El panel de Cloudinary la muestra como «CLOUDINARY_URL=cloudinary://…».
        if valor.upper().startswith("CLOUDINARY_URL="):
            valor = valor.split("=", 1)[1].strip().strip("'\"")
        partes = urlsplit(valor)
        if partes.scheme != "cloudinary" or not partes.hostname:
            return None
        if not partes.username or not partes.password:
            return None
        return partes.hostname, unquote(partes.username), unquote(partes.password)

    @property
    def cookies_seguras(self) -> bool:
        # En producción las cookies deben ser Secure. En desarrollo local HTTP se
        # permite Secure=False; SameSite=Strict compensa en el mismo sitio.
        return self.es_produccion

    @property
    def samesite_cookie(self) -> str:
        # El panel llama a la API en su mismo dominio (proxy de Vite en local y
        # de Cloudflare Pages Functions en producción): la cookie es de primera
        # parte, así que funciona en Safari/iPhone y puede ser Strict siempre.
        return "strict"

    @property
    def github_configurado(self) -> bool:
        return bool(self.GITHUB_TOKEN.strip())

    @property
    def cloudinary_configurado(self) -> bool:
        return self.credenciales_cloudinary is not None


@lru_cache
def obtener_configuracion() -> Configuracion:
    return Configuracion()


configuracion = obtener_configuracion()
