from datetime import datetime

from pydantic import Field, field_validator, model_validator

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
    # Productos (y color) en los que se usa la foto.
    vinculos: list["VinculoImagenSalida"] = Field(default_factory=list, validation_alias="vinculos_productos")


def _color_limpio(valor: str | None) -> str | None:
    return valor.strip() or None if isinstance(valor, str) else valor


class ImagenProductoCrear(ModeloORM):
    """Asocia una foto de la biblioteca a un producto y, si se indica, a un color.

    ``producto_id`` (una variante) se acepta por compatibilidad: la foto queda
    en el producto de esa variante.
    """

    modelo_id: int | None = Field(default=None, gt=0)
    producto_id: int | None = Field(default=None, gt=0)
    recurso_id: int = Field(gt=0)
    color: str | None = Field(default=None, max_length=60)
    posicion: int = Field(default=0, ge=0)
    es_principal: bool = False

    @field_validator("color")
    @classmethod
    def limpiar_color(cls, valor: str | None) -> str | None:
        return _color_limpio(valor)

    @model_validator(mode="after")
    def exigir_producto(self):
        if self.modelo_id is None and self.producto_id is None:
            raise ValueError("Elige el producto al que pertenece la foto.")
        return self


class ImagenProductoActualizar(ModeloORM):
    color: str | None = Field(default=None, max_length=60)
    posicion: int | None = Field(default=None, ge=0)
    es_principal: bool | None = None

    @field_validator("color")
    @classmethod
    def limpiar_color(cls, valor: str | None) -> str | None:
        return _color_limpio(valor)


class ImagenProductoSalida(ModeloORM):
    id: int
    modelo_id: int
    color: str | None = None
    recurso_id: int
    posicion: int
    es_principal: bool
    url: str
    texto_alternativo: str | None = None
    creado_en: datetime | None = None


class VinculoImagenSalida(ModeloORM):
    id: int
    modelo_id: int
    nombre_modelo: str
    color: str | None = None


RecursoMultimediaSalida.model_rebuild()
