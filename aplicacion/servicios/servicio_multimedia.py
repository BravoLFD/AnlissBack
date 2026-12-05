import logging

from fastapi import UploadFile
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.multimedia import (
    ImagenProductoActualizar,
    ImagenProductoCrear,
    ImagenProductoSalida,
    RecursoMultimediaSalida,
)
from aplicacion.integraciones.cliente_cloudinary import (
    CARPETAS_PERMITIDAS,
    ClienteCloudinary,
    cliente_cloudinary,
)
from aplicacion.modelos.multimedia import ImagenProducto, RecursoMultimedia
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado
from aplicacion.repositorios.repositorio_modelos import RepositorioModelos
from aplicacion.repositorios.repositorio_multimedia import RepositorioMultimedia
from aplicacion.repositorios.repositorio_productos import RepositorioProductos
from aplicacion.utilidades.archivos import validar_archivo_multimedia
from aplicacion.utilidades.paginacion import calcular_paginas

logger = logging.getLogger(__name__)


class ServicioMultimedia:
    def __init__(
        self, bd: Session, cliente: ClienteCloudinary | None = None
    ) -> None:
        self.bd = bd
        self.multimedia = RepositorioMultimedia(bd)
        self.productos = RepositorioProductos(bd)
        self.modelos = RepositorioModelos(bd)
        self.cliente = cliente or cliente_cloudinary

    # Biblioteca -----------------------------------------------------------
    def subir(
        self,
        *,
        archivo: UploadFile,
        tipo_recurso: str,
        carpeta: str | None,
        texto_alternativo: str | None,
    ) -> RecursoMultimediaSalida:
        tipo, tamano = validar_archivo_multimedia(archivo, tipo_recurso)
        carpeta_logica = (carpeta or "general").strip().lower()
        if carpeta_logica not in CARPETAS_PERMITIDAS:
            carpeta_logica = "general"

        archivo.file.seek(0)
        resultado = self.cliente.subir(
            archivo.file,
            tipo_recurso=tipo,
            carpeta=carpeta_logica,
            nombre_archivo=archivo.filename,
        )

        recurso = RecursoMultimedia(
            identificador_publico=resultado["public_id"],
            url=resultado["secure_url"],
            # Se guarda el tipo interno ("imagen"/"video"); Cloudinary devuelve
            # "image", que rompería las validaciones de asociación.
            tipo_recurso=tipo,
            formato=resultado.get("format"),
            bytes=resultado.get("bytes") or tamano,
            ancho=resultado.get("width"),
            alto=resultado.get("height"),
            carpeta=carpeta_logica,
            nombre_archivo_original=(
                resultado.get("original_filename") or archivo.filename
            ),
            texto_alternativo=(
                texto_alternativo.strip() if texto_alternativo else None
            ),
        )
        self.bd.add(recurso)
        try:
            self.bd.commit()
        except Exception:
            self.bd.rollback()
            try:
                self.cliente.eliminar(
                    recurso.identificador_publico, recurso.tipo_recurso
                )
            except Exception:  # pragma: no cover - limpieza best-effort
                logger.warning(
                    "No se pudo eliminar el recurso huérfano %s de Cloudinary",
                    recurso.identificador_publico,
                )
            raise

        self.bd.refresh(recurso)
        return RecursoMultimediaSalida.model_validate(recurso)

    def listar(
        self,
        *,
        tipo_recurso: str | None = None,
        carpeta: str | None = None,
        busqueda: str | None = None,
        pagina: int = 1,
        tamano_pagina: int = 24,
    ) -> Pagina[RecursoMultimediaSalida]:
        elementos, total = self.multimedia.listar(
            tipo_recurso=tipo_recurso,
            carpeta=carpeta,
            busqueda=busqueda,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
        )
        return Pagina[RecursoMultimediaSalida](
            elementos=[
                RecursoMultimediaSalida.model_validate(item) for item in elementos
            ],
            total=total,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            paginas=calcular_paginas(total, tamano_pagina),
        )

    def obtener(self, recurso_id: int) -> RecursoMultimedia:
        recurso = self.multimedia.obtener(recurso_id)
        if recurso is None:
            raise ErrorNoEncontrado("Recurso multimedia no encontrado.")
        return recurso

    def eliminar(self, recurso_id: int) -> None:
        recurso = self.obtener(recurso_id)
        identificador = recurso.identificador_publico
        tipo = recurso.tipo_recurso
        self.bd.delete(recurso)
        self.bd.commit()

        if self.cliente.configurado and not identificador.startswith("local:"):
            try:
                self.cliente.eliminar(identificador, tipo)
            except Exception:  # pragma: no cover - limpieza externa
                logger.warning(
                    "El recurso %s se eliminó de la base, pero no de Cloudinary (%s)",
                    recurso_id,
                    identificador,
                )

    # Imágenes de producto ------------------------------------------------
    # Las fotos cuelgan del producto (modelo). Con color, la tienda las muestra
    # cuando el cliente elige una variante de ese color; sin color son
    # generales y se usan para cualquier variante que no tenga fotos propias.
    def listar_imagenes_producto(
        self, modelo_id: int | None = None
    ) -> list[ImagenProductoSalida]:
        return [
            ImagenProductoSalida.model_validate(item)
            for item in self.multimedia.listar_imagenes_producto(modelo_id)
        ]

    def agregar_imagen_producto(
        self, datos: ImagenProductoCrear
    ) -> ImagenProductoSalida:
        modelo_id = datos.modelo_id
        if modelo_id is None:
            variante = self.productos.obtener(datos.producto_id)
            if variante is None:
                raise ErrorNoEncontrado("Producto no encontrado.")
            modelo_id = variante.modelo_id
        modelo = self.modelos.obtener(modelo_id)
        if modelo is None:
            raise ErrorNoEncontrado("Producto no encontrado.")
        recurso = self.obtener(datos.recurso_id)
        if recurso.tipo_recurso != "imagen":
            raise ErrorConflicto("Solo puedes asociar imágenes a un producto.")

        existentes = list(modelo.imagenes)
        if any(item.recurso_id == datos.recurso_id for item in existentes):
            raise ErrorConflicto(
                f"Esa foto ya está en «{modelo.nombre}». Cambia su color desde la ficha del producto."
            )
        color = self._color_de_variante(modelo, datos.color)

        posicion = datos.posicion
        if posicion <= 0 and existentes:
            posicion = max(item.posicion for item in existentes) + 1
        mismo_grupo = [item for item in existentes if (item.color or None) == color]
        if datos.es_principal:
            for item in mismo_grupo:
                item.es_principal = False

        imagen = ImagenProducto(
            modelo_id=modelo.id,
            recurso_id=datos.recurso_id,
            color=color,
            posicion=posicion,
            es_principal=datos.es_principal or not mismo_grupo,
            recurso=recurso,
        )
        modelo.imagenes.append(imagen)
        self.bd.commit()
        self.bd.refresh(imagen)
        return ImagenProductoSalida.model_validate(imagen)

    def actualizar_imagen_producto(
        self, imagen_id: int, datos: ImagenProductoActualizar
    ) -> ImagenProductoSalida:
        imagen = self.multimedia.obtener_imagen_producto(imagen_id)
        if imagen is None:
            raise ErrorNoEncontrado("Imagen de producto no encontrada.")
        cambios = datos.model_dump(exclude_unset=True)
        if "color" in cambios:
            imagen.color = self._color_de_variante(imagen.modelo, cambios["color"])
        if cambios.get("posicion") is not None:
            imagen.posicion = cambios["posicion"]
        if cambios.get("es_principal"):
            for otra in imagen.modelo.imagenes:
                if otra.id != imagen.id and (otra.color or None) == (imagen.color or None):
                    otra.es_principal = False
            imagen.es_principal = True
        elif cambios.get("es_principal") is False:
            imagen.es_principal = False
        self.bd.commit()
        self.bd.refresh(imagen)
        return ImagenProductoSalida.model_validate(imagen)

    @staticmethod
    def _color_de_variante(modelo, color: str | None) -> str | None:
        """Usa la escritura exacta del color de las variantes («Palo rosa»)."""
        if not color:
            return None
        colores = {
            (v.color or "").strip().lower(): v.color for v in modelo.variantes if v.color
        }
        if colores and color.strip().lower() not in colores:
            raise ErrorConflicto(
                f"«{modelo.nombre}» no tiene variantes de color «{color}». "
                f"Colores: {', '.join(sorted(colores.values()))}."
            )
        return colores.get(color.strip().lower(), color.strip())

    def eliminar_imagen_producto(self, imagen_id: int) -> None:
        imagen = self.multimedia.obtener_imagen_producto(imagen_id)
        if imagen is None:
            raise ErrorNoEncontrado("Imagen de producto no encontrada.")
        self.bd.delete(imagen)
        self.bd.commit()
