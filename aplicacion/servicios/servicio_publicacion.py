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
from aplicacion.modelos.catalogo import ModeloProducto
from aplicacion.modelos.publicacion import Publicacion
from aplicacion.nucleo.configuracion import (
    GITHUB_RAMA,
    GITHUB_REPO,
    GITHUB_RUTA_CATALOGO,
    Configuracion,
    configuracion,
)
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorServicioExterno
from aplicacion.repositorios.repositorio_modelos import RepositorioModelos

logger = logging.getLogger(__name__)

# Foto de relleno mientras el producto no tenga fotos propias.
IMAGEN_RESPALDO = "assets/images/general/foto-pendiente.svg"
TRANSFORMACION_CLOUDINARY = "f_auto,q_auto,c_limit,w_1200"
# «Últimas unidades» con 2 o menos. La tienda nunca muestra la cantidad exacta.
UMBRAL_ULTIMAS_UNIDADES = 2
# Tope de unidades por SKU en la bolsa (y nunca más de lo que hay). Se publica
# con tope para no exponer el inventario exacto de las variantes con más stock.
MAXIMO_POR_PEDIDO = 20
EJES = ("color", "material", "estilo")


def optimizar_url(url: str) -> str:
    """Pide a Cloudinary formato y calidad automáticos y un ancho razonable."""
    marcador = "/image/upload/"
    if "res.cloudinary.com" in url and marcador in url and TRANSFORMACION_CLOUDINARY not in url:
        return url.replace(marcador, f"{marcador}{TRANSFORMACION_CLOUDINARY}/", 1)
    return url


def estado_variante(existencia: int) -> str:
    if existencia <= 0:
        return "soldout"
    if existencia <= UMBRAL_ULTIMAS_UNIDADES:
        return "low"
    return "available"


def _urls(imagenes) -> list[str]:
    ordenadas = sorted(imagenes, key=lambda i: (not i.es_principal, i.posicion, i.id))
    return [optimizar_url(i.url) for i in ordenadas]


def modelo_para_tienda(modelo: ModeloProducto) -> dict | None:
    """Un producto con sus variantes a la venta; ``None`` si no hay nada que mostrar.

    Se ocultan los productos sin ninguna variante con existencias. Las
    variantes agotadas sí se publican para mostrarlas como «Agotado».
    """
    variantes = [v for v in modelo.variantes if v.habilitado]
    if not modelo.activo or not any(v.existencia > 0 for v in variantes):
        return None

    publicadas = []
    for v in variantes:
        existencia = max(v.existencia, 0)
        datos = {
            "sku": v.sku,
            "price": int(round(float(v.precio))),
            "status": estado_variante(existencia),
            "max": min(existencia, MAXIMO_POR_PEDIDO),
        }
        for eje in EJES:
            if getattr(v, eje):
                datos[eje] = getattr(v, eje)
        publicadas.append(datos)

    # Ejes con al menos un valor, en el orden en que aparecen las variantes.
    opciones = {
        eje: list(dict.fromkeys(getattr(v, eje) for v in variantes if getattr(v, eje)))
        for eje in EJES
    }
    opciones = {eje: valores for eje, valores in opciones.items() if valores}

    generales = _urls([i for i in modelo.imagenes if not i.color])
    por_color: dict[str, list[str]] = {}
    for color in opciones.get("color", []):
        propias = _urls([i for i in modelo.imagenes if (i.color or "").lower() == color.lower()])
        if propias:
            por_color[color] = propias
    imagenes = generales or next(iter(por_color.values()), [])

    disponibles = [v for v in variantes if v.existencia > 0]
    datos = {
        "id": modelo.slug,
        "name": modelo.nombre,
        "category": modelo.categoria.nombre,
        "price": int(round(min(float(v.precio) for v in disponibles))),
        "available": True,
        "badge": modelo.insignia or None,
        "summary": modelo.resumen or "",
        "description": modelo.descripcion or "",
        "features": modelo.lista_caracteristicas,
        "images": imagenes or [IMAGEN_RESPALDO],
        "options": opciones,
        "variants": publicadas,
    }
    if not imagenes:
        datos["placeholder"] = True
    if por_color:
        datos["imagesByColor"] = por_color
        if not generales:
            # Un color sin foto propia no debe mostrar la de otro color.
            datos["colorPhotosOnly"] = True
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
        self.modelos = RepositorioModelos(bd)

    def _catalogo(self) -> tuple[list[dict], str]:
        productos = [
            datos
            for datos in (modelo_para_tienda(m) for m in self.modelos.listar_para_publicar())
            if datos is not None
        ]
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
        """Huella de disponibilidad: «SKU:estado» de cada variante publicada."""
        return sorted(
            f"{variante['sku']}:{variante['status']}"
            for producto in productos
            for variante in producto.get("variants", [])
        )

    def publicar_si_cambia_disponibilidad(self) -> ResultadoPublicacion | None:
        """Publica solo si alguna variante se agotó, quedó en «Últimas unidades»
        o volvió a tener unidades.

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
        # A mano no se publica una tienda vacía (suele ser un error). La
        # publicación automática sí: si todo se agotó, la tienda debe saberlo.
        if not productos and not automatica:
            raise ErrorConflicto(
                "No hay productos con unidades disponibles: activa al menos uno con "
                "existencias para no dejar la tienda vacía."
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
