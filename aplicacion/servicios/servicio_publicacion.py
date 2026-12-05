"""Publicación del catálogo estático de la tienda.

La tienda pública no consulta esta API: lee ``js/products.js``, un archivo
estático que este servicio genera con los productos habilitados y escribe en el
repositorio de la tienda. Cloudflare (Workers Builds) lo redespliega en ~1 minuto, así los
visitantes nunca esperan a que el servidor (Render) despierte.
"""

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from aplicacion.esquemas.publicacion import EstadoPublicacion, ResultadoPublicacion
from aplicacion.integraciones.cliente_github import ClienteGitHub
from aplicacion.modelos.catalogo import Producto
from aplicacion.modelos.publicacion import Publicacion
from aplicacion.nucleo.configuracion import (
    GITHUB_RAMA,
    GITHUB_REPO,
    GITHUB_RUTA_CATALOGO,
    Configuracion,
    configuracion,
)
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorServicioExterno
from aplicacion.repositorios.repositorio_productos import RepositorioProductos

logger = logging.getLogger(__name__)

IMAGEN_RESPALDO = "assets/images/general/textura.webp"
TRANSFORMACION_CLOUDINARY = "f_auto,q_auto,c_limit,w_1200"


def optimizar_url(url: str) -> str:
    """Pide a Cloudinary formato y calidad automáticos y un ancho razonable."""
    marcador = "/image/upload/"
    if "res.cloudinary.com" in url and marcador in url and TRANSFORMACION_CLOUDINARY not in url:
        return url.replace(marcador, f"{marcador}{TRANSFORMACION_CLOUDINARY}/", 1)
    return url


def producto_para_tienda(producto: Producto) -> dict:
    disponible = producto.disponible
    nota = producto.nota_stock or ("Disponible" if disponible else "Agotado por ahora")
    imagenes = sorted(producto.imagenes, key=lambda i: (not i.es_principal, i.posicion, i.id))
    datos = {
        "id": producto.slug,
        "name": producto.nombre,
        "category": producto.categoria.nombre,
        "price": int(round(float(producto.precio))),
        "available": disponible,
        "badge": producto.insignia or None,
        "stock": nota,
        "summary": producto.resumen or "",
        "description": producto.descripcion or "",
        "features": producto.lista_caracteristicas,
        "images": [optimizar_url(i.url) for i in imagenes] or [IMAGEN_RESPALDO],
    }
    # Solo los productos con opciones llevan estas claves: así la huella (y la
    # publicación automática) no cambia para el resto del catálogo.
    if producto.grupo and producto.opcion:
        datos["group"] = producto.grupo
        datos["option"] = producto.opcion
    return datos


def generar_archivo(productos: list[dict], generado_en: datetime) -> str:
    datos = json.dumps(productos, ensure_ascii=False, indent=2)
    return f"""/**
 * ANLISS · Catálogo de productos
 * ---------------------------------------------------------------------------
 * ARCHIVO GENERADO por el panel administrativo («Publicar catálogo»).
 * No lo edites a mano: tus cambios se perderán en la próxima publicación.
 * Generado: {generado_en.strftime("%Y-%m-%d %H:%M")} UTC · {len(productos)} productos
 */
(function () {{
  'use strict';

  function deepFreeze(value) {{
    if (value && typeof value === 'object') {{
      Object.values(value).forEach(deepFreeze);
      Object.freeze(value);
    }}
    return value;
  }}

  const PRODUCTS = deepFreeze({datos});

  const CATEGORIES = Object.freeze([
    'Todos',
    ...new Set(PRODUCTS.map((product) => product.category)),
  ]);

  window.ANLISS_PRODUCTS = PRODUCTS;
  window.ANLISS_CATEGORIES = CATEGORIES;
}})();
"""


class ServicioPublicacion:
    def __init__(self, bd: Session, ajustes: Configuracion | None = None) -> None:
        self.bd = bd
        self.ajustes = ajustes or configuracion
        self.productos = RepositorioProductos(bd)

    def _catalogo(self) -> tuple[list[dict], str]:
        productos = [producto_para_tienda(p) for p in self.productos.listar_para_publicar()]
        huella = hashlib.sha256(
            json.dumps(productos, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return productos, huella

    def _ultima(self) -> Publicacion | None:
        return self.bd.scalar(
            select(Publicacion)
            .where(Publicacion.error.is_(None))
            .order_by(Publicacion.creado_en.desc(), Publicacion.id.desc())
            .limit(1)
        )

    def _destino(self) -> str:
        if self.ajustes.RUTA_CATALOGO_LOCAL.strip():
            return f"local:{self.ajustes.RUTA_CATALOGO_LOCAL.strip()}"
        if self.ajustes.github_configurado:
            return f"github:{GITHUB_REPO}@{GITHUB_RAMA}/{GITHUB_RUTA_CATALOGO}"
        return ""

    def estado(self) -> EstadoPublicacion:
        productos, huella = self._catalogo()
        ultima = self._ultima()
        return EstadoPublicacion(
            configurado=bool(self._destino()),
            hay_cambios=ultima is None or ultima.huella != huella,
            cantidad_productos=len(productos),
            ultima_publicacion=ultima.creado_en if ultima else None,
            ultimo_commit=ultima.commit_sha if ultima else None,
        )

    def vista_previa(self) -> list[dict]:
        return self._catalogo()[0]

    @staticmethod
    def _disponibles(productos: list[dict]) -> list[str]:
        return sorted(p["id"] for p in productos if p["available"])

    def publicar_si_cambia_disponibilidad(self) -> ResultadoPublicacion | None:
        """Publica solo si algún producto se agotó o volvió a tener unidades.

        Compara con lo que salió en la última publicación exitosa. Publica el
        catálogo completo, así que también salen los demás cambios pendientes.
        """
        if not self._destino():
            return None
        productos, _ = self._catalogo()
        ultima = self._ultima()
        if ultima is not None and ultima.disponibles is not None:
            if json.loads(ultima.disponibles) == self._disponibles(productos):
                return None
        return self.publicar(automatica=True)

    def publicar(self, automatica: bool = False) -> ResultadoPublicacion:
        destino = self._destino()
        if not destino:
            raise ErrorServicioExterno(
                "La publicación no está configurada: falta GITHUB_TOKEN."
            )
        productos, huella = self._catalogo()
        if not productos:
            raise ErrorConflicto(
                "No hay productos habilitados: publica al menos uno para no dejar la tienda vacía."
            )
        ahora = datetime.now(timezone.utc)
        contenido = generar_archivo(productos, ahora)
        registro = Publicacion(
            huella=huella,
            cantidad_productos=len(productos),
            destino=destino,
            disponibles=json.dumps(self._disponibles(productos)),
        )
        try:
            if destino.startswith("local:"):
                ruta = Path(self.ajustes.RUTA_CATALOGO_LOCAL.strip())
                ruta.write_text(contenido, encoding="utf-8")
                registro.commit_sha = None
            else:
                cliente = ClienteGitHub(
                    self.ajustes.GITHUB_TOKEN, GITHUB_REPO, GITHUB_RAMA
                )
                registro.commit_sha = cliente.escribir_archivo(
                    GITHUB_RUTA_CATALOGO,
                    contenido,
                    (
                        f"Catálogo: disponibilidad actualizada ({len(productos)} productos)"
                        if automatica
                        else f"Catálogo: publicación desde el panel ({len(productos)} productos)"
                    ),
                )
        except Exception as exc:
            registro.error = str(exc)[:1000]
            self.bd.add(registro)
            self.bd.commit()
            logger.exception("Falló la publicación del catálogo")
            if isinstance(exc, ErrorServicioExterno):
                raise
            raise ErrorServicioExterno("No fue posible publicar el catálogo.") from exc

        self.bd.add(registro)
        self.bd.commit()
        return ResultadoPublicacion(
            cantidad_productos=len(productos),
            commit_sha=registro.commit_sha,
            publicado_en=ahora,
            mensaje=(
                "Catálogo publicado. La tienda se actualiza en 1 o 2 minutos."
                if registro.commit_sha is not None
                else "Catálogo escrito en el archivo local de la tienda."
            ),
        )


def publicar_si_cambia_disponibilidad(bd: Session) -> None:
    """Publicación automática tras ventas y ajustes de inventario.

    Nunca hace fallar la operación que la llamó: si GitHub no responde, el
    intento queda registrado y el panel sigue mostrando «Cambios sin publicar».
    """
    try:
        ServicioPublicacion(bd).publicar_si_cambia_disponibilidad()
    except Exception:  # noqa: BLE001 - la venta ya quedó guardada
        bd.rollback()
        logger.warning("No se pudo publicar automáticamente el catálogo", exc_info=True)
