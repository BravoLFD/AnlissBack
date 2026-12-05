"""Esquemas del producto tal como lo ve el cliente (``ModeloProducto``)."""

from datetime import datetime

from pydantic import Field, field_validator

from aplicacion.esquemas.categoria import CategoriaSalida
from aplicacion.esquemas.comunes import ModeloORM
from aplicacion.esquemas.multimedia import ImagenProductoSalida
from aplicacion.esquemas.producto import AtributosVariante, limpiar_lista, vacio_a_nulo


class ModeloCrear(ModeloORM):
    nombre: str = Field(min_length=1, max_length=160)
    slug: str | None = Field(default=None, max_length=120)
    resumen: str = Field(default="", max_length=300)
    descripcion: str = Field(default="", max_length=4000)
    caracteristicas: list[str] = Field(default_factory=list, max_length=12)
    insignia: str | None = Field(default=None, max_length=40)
    orden: int = Field(default=0, ge=0)
    categoria_id: int = Field(gt=0)
    activo: bool = True
    variantes: list[AtributosVariante] = Field(default_factory=list, max_length=80)

    @field_validator("nombre", "resumen", "descripcion")
    @classmethod
    def limpiar_texto(cls, valor: str) -> str:
        return valor.strip()

    @field_validator("slug", "insignia")
    @classmethod
    def texto_vacio_a_nulo(cls, valor: str | None) -> str | None:
        return vacio_a_nulo(valor)

    @field_validator("caracteristicas")
    @classmethod
    def limpiar_caracteristicas(cls, valores: list[str]) -> list[str]:
        return limpiar_lista(valores) or []


class ModeloActualizar(ModeloORM):
    nombre: str | None = Field(default=None, min_length=1, max_length=160)
    slug: str | None = Field(default=None, max_length=120)
    resumen: str | None = Field(default=None, max_length=300)
    descripcion: str | None = Field(default=None, max_length=4000)
    caracteristicas: list[str] | None = Field(default=None, max_length=12)
    insignia: str | None = Field(default=None, max_length=40)
    orden: int | None = Field(default=None, ge=0)
    categoria_id: int | None = Field(default=None, gt=0)
    activo: bool | None = None

    @field_validator("nombre", "resumen", "descripcion")
    @classmethod
    def limpiar_texto(cls, valor: str | None) -> str | None:
        return valor.strip() if isinstance(valor, str) else valor

    @field_validator("slug", "insignia")
    @classmethod
    def texto_vacio_a_nulo(cls, valor: str | None) -> str | None:
        return vacio_a_nulo(valor)

    @field_validator("caracteristicas")
    @classmethod
    def limpiar_caracteristicas(cls, valores: list[str] | None) -> list[str] | None:
        return limpiar_lista(valores)


class VarianteResumen(ModeloORM):
    id: int
    sku: str
    nombre: str
    color: str | None = None
    material: str | None = None
    estilo: str | None = None
    etiqueta_variante: str = ""
    orden: int = 0
    costo: float
    precio: float
    habilitado: bool
    disponible: bool
    existencia: int
    existencia_minima: int
    inventario_bajo: bool
    margen_utilidad: float


class ModeloSalida(ModeloORM):
    id: int
    nombre: str
    slug: str
    resumen: str = ""
    descripcion: str = ""
    caracteristicas: list[str] = Field(default_factory=list, validation_alias="lista_caracteristicas")
    insignia: str | None = None
    orden: int = 0
    categoria_id: int
    categoria: CategoriaSalida
    activo: bool
    disponible: bool
    precio_desde: float
    precio_hasta: float
    existencia_total: int
    variantes_disponibles: int
    url_imagen_principal: str | None = None
    variantes: list[VarianteResumen] = Field(default_factory=list)
    imagenes: list[ImagenProductoSalida] = Field(default_factory=list)
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None
