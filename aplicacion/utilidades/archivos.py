from fastapi import UploadFile

from aplicacion.modelos.enumeraciones import TipoRecurso
from aplicacion.nucleo.excepciones import ErrorArchivoMultimedia

TIPOS_MIME_IMAGEN = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/avif",
    "image/gif",
}
EXTENSIONES_IMAGEN = {"jpg", "jpeg", "png", "webp", "avif", "gif"}
TIPOS_MIME_VIDEO = {"video/mp4", "video/webm", "video/quicktime"}
EXTENSIONES_VIDEO = {"mp4", "webm", "mov"}


def _tamano_archivo(archivo: UploadFile) -> int:
    if getattr(archivo, "size", None) is not None:
        return int(archivo.size)
    posicion = archivo.file.tell()
    archivo.file.seek(0, 2)
    tamano = archivo.file.tell()
    archivo.file.seek(posicion)
    return tamano


def _leer_cabecera(archivo: UploadFile, longitud: int = 16) -> bytes:
    """Lee los primeros bytes sin alterar la posición del archivo."""
    posicion = archivo.file.tell()
    archivo.file.seek(0)
    cabecera = archivo.file.read(longitud)
    archivo.file.seek(posicion)
    return cabecera


def _firma_coincide(cabecera: bytes, extension: str) -> bool:
    """Comprueba la firma binaria real, no solo el nombre y el MIME declarados."""
    if extension in {"jpg", "jpeg"}:
        return cabecera.startswith(b"\xff\xd8\xff")
    if extension == "png":
        return cabecera.startswith(b"\x89PNG\r\n\x1a\n")
    if extension == "gif":
        return cabecera.startswith((b"GIF87a", b"GIF89a"))
    if extension == "webp":
        return cabecera[:4] == b"RIFF" and cabecera[8:12] == b"WEBP"
    if extension == "avif":
        marca = cabecera[8:12]
        return (
            cabecera[4:8] == b"ftyp"
            and marca in {b"avif", b"avis", b"mif1", b"msf1"}
        )
    if extension in {"mp4", "mov"}:
        return cabecera[4:8] == b"ftyp"
    if extension == "webm":
        return cabecera.startswith(b"\x1aE\xdf\xa3")
    return False


def validar_archivo_multimedia(
    archivo: UploadFile, tipo_recurso: TipoRecurso | str
) -> tuple[str, int]:
    """Valida tipo MIME, firma binaria y extensión. Devuelve (tipo, tamaño).

    El tamaño se calcula solo para descartar archivos vacíos y para registrar
    los metadatos del recurso; la aplicación no impone un tope de bytes ni de
    duración. Los límites que existan dependen de Cloudinary, del plan
    contratado y de la infraestructura de despliegue.
    """
    if not archivo or not archivo.filename:
        raise ErrorArchivoMultimedia("Debes seleccionar un archivo.")

    try:
        tipo = TipoRecurso(tipo_recurso)
    except ValueError as exc:
        raise ErrorArchivoMultimedia(
            "El tipo de recurso debe ser 'imagen' o 'video'."
        ) from exc

    nombre_archivo = archivo.filename.strip()
    extension = (
        nombre_archivo.rsplit(".", 1)[-1].lower() if "." in nombre_archivo else ""
    )
    tipo_contenido = (archivo.content_type or "").lower()

    if tipo is TipoRecurso.IMAGEN:
        if extension not in EXTENSIONES_IMAGEN or (
            tipo_contenido and tipo_contenido not in TIPOS_MIME_IMAGEN
        ):
            raise ErrorArchivoMultimedia(
                "Formato de imagen no permitido. Usa JPG, PNG, WEBP, AVIF o GIF."
            )
        tamano = _tamano_archivo(archivo)
        if tamano <= 0:
            raise ErrorArchivoMultimedia("El archivo está vacío.")
        if not _firma_coincide(_leer_cabecera(archivo), extension):
            raise ErrorArchivoMultimedia(
                "El contenido del archivo no coincide con una imagen válida."
            )
        return tipo.value, tamano

    if extension not in EXTENSIONES_VIDEO or (
        tipo_contenido and tipo_contenido not in TIPOS_MIME_VIDEO
    ):
        raise ErrorArchivoMultimedia(
            "Formato de video no permitido. Usa MP4, WEBM o MOV."
        )
    tamano = _tamano_archivo(archivo)
    if tamano <= 0:
        raise ErrorArchivoMultimedia("El archivo está vacío.")
    if not _firma_coincide(_leer_cabecera(archivo), extension):
        raise ErrorArchivoMultimedia(
            "El contenido del archivo no coincide con un video válido."
        )
    return tipo.value, tamano
