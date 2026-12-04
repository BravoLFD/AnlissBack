from datetime import datetime

from pydantic import Field

from aplicacion.esquemas.comunes import ModeloORM
from aplicacion.modelos.enumeraciones import TipoRecurso


class RecursoMultimediaSalida(ModeloORM):
    id: int
    identificador_publico: str
    url: str
    tipo_recurso: TipoRecurso
    formato: str | None = None
    bytes: int | None = None
    ancho: int | None = None
    alto: int | None = None
    carpeta: str | None = None
    nombre_archivo_original: str | None = None
    texto_alternativo: str | None = None
    creado_en: datetime


class ImagenProductoCrear(ModeloORM):
    producto_id: int = Field(gt=0)
    recurso_id: int = Field(gt=0)
    posicion: int = Field(default=0, ge=0)
    es_principal: bool = False


class ImagenProductoSalida(ModeloORM):
    id: int
    producto_id: int
    recurso_id: int
    posicion: int
    es_principal: bool
    url: str
    texto_alternativo: str | None = None
    creado_en: datetime | None = None
