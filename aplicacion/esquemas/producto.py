"""Esquemas de variantes (``Producto``): cada SKU con su precio e inventario.

Los precios son pesos colombianos enteros. El nombre de la variante se arma
solo («Neceser · Gris · Lona · Peludo») a partir del producto y sus atributos.
"""

import re
from datetime import datetime
from decimal import Decimal

from pydantic import Field, field_validator, model_validator

from aplicacion.esquemas.categoria import CategoriaSalida
from aplicacion.esquemas.comunes import ModeloORM
from aplicacion.esquemas.multimedia import ImagenProductoSalida

RE_SKU = re.compile(r"^[A-Z0-9][A-Z0-9._\-]{0,39}$")
MENSAJE_SKU = "El SKU solo admite letras, números, guiones y puntos (p. ej. NEC-L-GRP)."


def limpiar_lista(valores: list[str] | None) -> list[str] | None:
    if valores is None:
        return None
    return [v.strip() for v in valores if v and v.strip()]


def vacio_a_nulo(valor: str | None) -> str | None:
    return valor.strip() or None if isinstance(valor, str) else valor


def normalizar_sku(valor: str | None) -> str | None:
    """Mayúsculas y sin espacios; ``None`` si viene vacío."""
    if valor is None:
        return None
    sku = re.sub(r"\s+", "-", valor.strip().upper())
    if not sku:
        return None
    if not RE_SKU.match(sku):
        raise ValueError(MENSAJE_SKU)
    return sku


def pesos_enteros(valor: Decimal | None) -> Decimal | None:
    if valor is not None and valor != valor.to_integral_value():
        raise ValueError("Escribe el valor en pesos, sin decimales.")
    return valor


class AtributosVariante(ModeloORM):
    """Campos comunes al crear una variante."""

    sku: str | None = Field(default=None, max_length=40)
    color: str | None = Field(default=None, max_length=60)
    material: str | None = Field(default=None, max_length=60)
    estilo: str | None = Field(default=None, max_length=60)
    orden: int = Field(default=0, ge=0)
    costo: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    precio: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    habilitado: bool = True
    existencia_inicial: int = Field(default=0, ge=0)
    existencia_minima: int = Field(default=0, ge=0)

    @field_validator("sku")
    @classmethod
    def validar_sku(cls, valor: str | None) -> str | None:
        return normalizar_sku(valor)

    @field_validator("color", "material", "estilo")
    @classmethod
    def atributo_vacio_a_nulo(cls, valor: str | None) -> str | None:
        return vacio_a_nulo(valor)

    @field_validator("costo", "precio")
    @classmethod
    def validar_pesos(cls, valor: Decimal) -> Decimal:
        return pesos_enteros(valor)


class ProductoCrear(AtributosVariante):
    """Crea una variante.

    Con ``modelo_id`` se agrega a un producto existente. Sin él se crea
    también el producto (con ``nombre`` y ``categoria_id``), como hacía el
    formulario anterior: así un producto sencillo sigue siendo un solo paso.
    """

    modelo_id: int | None = Field(default=None, gt=0)
    nombre: str | None = Field(default=None, max_length=160)
    categoria_id: int | None = Field(default=None, gt=0)
    slug: str | None = Field(default=None, max_length=120)
    resumen: str = Field(default="", max_length=300)
    descripcion: str = Field(default="", max_length=4000)
    caracteristicas: list[str] = Field(default_factory=list, max_length=12)
    insignia: str | None = Field(default=None, max_length=40)

    @field_validator("nombre", "slug", "insignia")
    @classmethod
    def texto_vacio_a_nulo(cls, valor: str | None) -> str | None:
        return vacio_a_nulo(valor)

    @field_validator("resumen", "descripcion")
    @classmethod
    def limpiar_texto(cls, valor: str) -> str:
        return valor.strip()

    @field_validator("caracteristicas")
    @classmethod
    def limpiar_caracteristicas(cls, valores: list[str]) -> list[str]:
        return limpiar_lista(valores) or []

    @model_validator(mode="after")
    def exigir_producto(self):
        if self.modelo_id is None and not (self.nombre and self.categoria_id):
            raise ValueError("Indica el producto al que pertenece la variante, o su nombre y categoría.")
        return self


class ProductoActualizar(ModeloORM):
    sku: str | None = Field(default=None, max_length=40)
    color: str | None = Field(default=None, max_length=60)
    material: str | None = Field(default=None, max_length=60)
    estilo: str | None = Field(default=None, max_length=60)
    orden: int | None = Field(default=None, ge=0)
    costo: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    precio: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    habilitado: bool | None = None
    existencia_minima: int | None = Field(default=None, ge=0)

    @field_validator("sku")
    @classmethod
    def validar_sku(cls, valor: str | None) -> str | None:
        sku = normalizar_sku(valor)
        if valor is not None and sku is None:
            raise ValueError("El SKU no puede quedar vacío.")
        return sku

    @field_validator("color", "material", "estilo")
    @classmethod
    def atributo_vacio_a_nulo(cls, valor: str | None) -> str | None:
        return vacio_a_nulo(valor)

    @field_validator("costo", "precio")
    @classmethod
    def validar_pesos(cls, valor: Decimal | None) -> Decimal | None:
        return pesos_enteros(valor)


class ProductoRapido(ModeloORM):
    """Edición rápida desde la lista de variantes: precio, existencias o visibilidad.

    ``existencia`` es la cantidad real contada: la diferencia queda como
    movimiento de inventario («Ajuste rápido»).
    """

    precio: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    existencia: int | None = Field(default=None, ge=0, le=100000)
    habilitado: bool | None = None

    @field_validator("precio")
    @classmethod
    def validar_pesos(cls, valor: Decimal | None) -> Decimal | None:
        return pesos_enteros(valor)


class ProductoSalida(ModeloORM):
    id: int
    modelo_id: int
    nombre_modelo: str
    sku: str
    color: str | None = None
    material: str | None = None
    estilo: str | None = None
    etiqueta_variante: str = ""
    nombre: str
    slug: str
    resumen: str = ""
    descripcion: str = ""
    caracteristicas: list[str] = Field(default_factory=list, validation_alias="lista_caracteristicas")
    insignia: str | None = None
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
