"""Escritura de un archivo en un repositorio de GitHub (API de contenidos).

Solo se usa para publicar el catálogo estático. Se emplea la biblioteca
estándar para no añadir dependencias. El token debe ser de grano fino, con
permiso *Contents: read and write* únicamente sobre el repositorio de la tienda.
"""

import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from aplicacion.nucleo.excepciones import ErrorServicioExterno

logger = logging.getLogger(__name__)

API = "https://api.github.com"
TIEMPO_ESPERA = 20
# Lo que suele colarse al pegar el token en el panel de Render.
_PREFIJOS_PEGADOS = ("github_token=", "bearer ", "token ")
_COMILLAS = "\"'«»“”‘’`"


def limpiar_token(token: str) -> str:
    """Quita comillas, espacios, saltos de línea y prefijos copiados de más
    («GITHUB_TOKEN=», «Bearer »). Un token de GitHub nunca los contiene."""
    limpio = token.strip().strip(_COMILLAS).strip()
    for prefijo in _PREFIJOS_PEGADOS:
        if limpio.lower().startswith(prefijo):
            limpio = limpio[len(prefijo):]
    return "".join(limpio.split()).strip(_COMILLAS)


def mensaje_error(codigo: int, detalle: str, repositorio: str, rama: str) -> str:
    """Qué pasó y cómo se resuelve, en palabras de quien usa el panel."""
    if codigo == 401:
        motivo = (
            "GitHub rechazó el token de publicación porque venció, fue revocado o "
            "se copió incompleto. Hay que crear uno nuevo (permiso «Contents: read "
            f"and write» sobre {repositorio}) y reemplazar GITHUB_TOKEN en Render."
        )
    elif codigo == 403 and "rate limit" in detalle.lower():
        motivo = "GitHub limitó las solicitudes por un momento. Intenta de nuevo en unos minutos."
    elif codigo == 403:
        motivo = (
            f"el token no tiene permiso para escribir en {repositorio}. Hay que darle "
            "«Contents: read and write» en GitHub o crear uno nuevo con ese permiso."
        )
    elif codigo == 404:
        motivo = (
            f"el token no tiene acceso al repositorio {repositorio} o la rama «{rama}» "
            "no existe. Al crear el token, elige ese repositorio en «Repository access»."
        )
    elif codigo == 409:
        motivo = "el catálogo cambió en GitHub mientras se publicaba. Intenta de nuevo."
    else:
        motivo = "GitHub respondió con un error. Intenta de nuevo en unos minutos."
    return (
        f"La tienda no se actualizó: {motivo} Tus cambios siguen guardados en el panel. "
        f"(GitHub {codigo})"
    )


class ClienteGitHub:
    def __init__(self, token: str, repositorio: str, rama: str) -> None:
        self.token = limpiar_token(token)
        self.repositorio = repositorio.strip()
        self.rama = rama.strip() or "main"

    def _solicitud(self, metodo: str, ruta: str, cuerpo: dict | None = None) -> dict | None:
        datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
        solicitud = urllib.request.Request(
            f"{API}{ruta}",
            data=datos,
            method=metodo,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "anliss-panel",
                **({"Content-Type": "application/json"} if datos else {}),
            },
        )
        try:
            with urllib.request.urlopen(solicitud, timeout=TIEMPO_ESPERA) as respuesta:
                return json.loads(respuesta.read() or b"null")
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and metodo == "GET":
                return None
            detalle = exc.read().decode("utf-8", "ignore")[:300]
            logger.warning("GitHub respondió %s a %s %s: %s", exc.code, metodo, ruta, detalle)
            raise ErrorServicioExterno(
                mensaje_error(exc.code, detalle, self.repositorio, self.rama)
            ) from exc
        except urllib.error.URLError as exc:
            raise ErrorServicioExterno(
                "La tienda no se actualizó: no fue posible conectar con GitHub. "
                "Tus cambios siguen guardados en el panel; intenta de nuevo en unos minutos."
            ) from exc

    def escribir_archivo(self, ruta: str, contenido: str, mensaje: str) -> str:
        """Crea o reemplaza el archivo y devuelve el SHA del commit."""
        ruta_url = urllib.parse.quote(ruta.strip("/"))
        actual = self._solicitud(
            "GET", f"/repos/{self.repositorio}/contents/{ruta_url}?ref={urllib.parse.quote(self.rama)}"
        )
        cuerpo = {
            "message": mensaje,
            "content": base64.b64encode(contenido.encode("utf-8")).decode("ascii"),
            "branch": self.rama,
        }
        if actual and actual.get("sha"):
            cuerpo["sha"] = actual["sha"]
        respuesta = self._solicitud("PUT", f"/repos/{self.repositorio}/contents/{ruta_url}", cuerpo)
        return ((respuesta or {}).get("commit") or {}).get("sha", "")
