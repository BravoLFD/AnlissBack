"""Escritura de un archivo en un repositorio de GitHub (API de contenidos).

Solo se usa para publicar el catálogo estático. Se emplea la biblioteca
estándar para no añadir dependencias. El token debe ser de grano fino, con
permiso *Contents: read and write* únicamente sobre el repositorio de la tienda.
"""

import base64
import json
import urllib.error
import urllib.parse
import urllib.request

from aplicacion.nucleo.excepciones import ErrorServicioExterno

API = "https://api.github.com"
TIEMPO_ESPERA = 20


class ClienteGitHub:
    def __init__(self, token: str, repositorio: str, rama: str) -> None:
        self.token = token.strip()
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
            raise ErrorServicioExterno(
                f"GitHub respondió {exc.code} al publicar el catálogo. {detalle}"
            ) from exc
        except urllib.error.URLError as exc:
            raise ErrorServicioExterno("No fue posible conectar con GitHub.") from exc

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
