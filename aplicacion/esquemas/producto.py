from datetime import datetime
from decimal import Decimal

from pydantic import Field, field_validator, model_validator

from aplicacion.esquemas.categoria import CategoriaSalida
from aplicacion.esquemas.comunes import ModeloORM
from aplicacion.esquemas.multimedia import ImagenProductoSalida


def _limpiar_lista(valores: list[str] | None) -> list[str] | None:
    if valores is None:
        return None
    return [v.strip() for v in valores if v and v.strip()]


def validar_grupo_y_opcion(grupo: str | None, opcion: str | None) -> None:
    """Una opción siempre pertenece a un grupo, y un grupo necesita su opción."""
    if grupo and not opcion:
        raise ValueError("Escribe la opción (p. ej. «Con corazón») o deja vacío el grupo.")
    if opcion and not grupo:
        raise ValueError("Escribe el grupo (p. ej. «Monedero pequeño») o deja vacía la opción.")


class ProductoCrear(ModeloORM):
    nombre: str = Field(min_length=1, max_length=160)
    slug: str | None = Field(default=None, max_length=120)
    resumen: str = Field(default="", max_length=300)
    descripcion: str = Field(default="", max_length=4000)
    caracteristicas: list[str] = Field(default_factory=list, max_length=12)
    insignia: str | None = Field(default=None, max_length=40)
    nota_stock: str | None = Field(default=None, max_length=120)
    grupo: str | None = Field(default=None, max_length=120)
    opcion: str | None = Field(default=None, max_length=60)
    orden: int = Field(default=0, ge=0)
    costo: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    precio: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    categoria_id: int = Field(gt=0)
    habilitado: bool = True
    existencia_inicial: int = Field(default=0, ge=0)
    existencia_minima: int = Field(default=0, ge=0)

    @field_validator("nombre", "descripcion", "resumen")
    @classmethod
    def limpiar_texto(cls, valor: str) -> str:
        return valor.strip()

    @field_validator("insignia", "nota_stock", "slug", "grupo", "opcion")
    @classmethod
    def vacio_a_nulo(cls, valor: str | None) -> str | None:
        return valor.strip() or None if isinstance(valor, str) else valor

    @field_validator("caracteristicas")
    @classmethod
    def limpiar_caracteristicas(cls, valores: list[str]) -> list[str]:
        return _limpiar_lista(valores) or []

    @model_validator(mode="after")
    def grupo_y_opcion_juntos(self):
        validar_grupo_y_opcion(self.grupo, self.opcion)
        return self


class ProductoActualizar(ModeloORM):
    nombre: str | None = Field(default=None, min_length=1, max_length=160)
    slug: str | None = Field(default=None, max_length=120)
    resumen: str | None = Field(default=None, max_length=300)
    descripcion: str | None = Field(default=None, max_length=4000)
    caracteristicas: list[str] | None = Field(default=None, max_length=12)
    insignia: str | None = Field(default=None, max_length=40)
    nota_stock: str | None = Field(default=None, max_length=120)
    grupo: str | None = Field(default=None, max_length=120)
    opcion: str | None = Field(default=None, max_length=60)
    orden: int | None = Field(default=None, ge=0)
    costo: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    precio: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    categoria_id: int | None = Field(default=None, gt=0)
    habilitado: bool | None = None
    existencia_minima: int | None = Field(default=None, ge=0)

    @field_validator("nombre", "descripcion", "resumen")
    @classmethod
    def limpiar_texto_opcional(cls, valor: str | None) -> str | None:
        return valor.strip() if isinstance(valor, str) else valor

    @field_validator("insignia", "nota_stock", "grupo", "opcion")
    @classmethod
    def vacio_a_nulo(cls, valor: str | None) -> str | None:
        return valor.strip() or None if isinstance(valor, str) else valor

    @field_validator("caracteristicas")
    @classmethod
    def limpiar_caracteristicas(cls, valores: list[str] | None) -> list[str] | None:
        return _limpiar_lista(valores)


class ProductoSalida(ModeloORM):
    id: int
    nombre: str
    slug: str
    resumen: str = ""
    descripcion: str
    caracteristicas: list[str] = Field(default_factory=list, validation_alias="lista_caracteristicas")
    insignia: str | None = None
    nota_stock: str | None = None
    grupo: str | None = None
    opcion: str | None = None
    orden: int = 0
    costo: float
    precio: float
    categoria_id: int
    categoria: CategoriaSalida
    habilitado: bool
    disponible: bool
    existencia: int
    existencia_minima: int
    inventario_bajo: bool
    utilidad_estimada: float
    margen_utilidad: float
    url_imagen_principal: str | None = None
    imagenes: list[ImagenProductoSalida] = Field(default_factory=list)
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None
