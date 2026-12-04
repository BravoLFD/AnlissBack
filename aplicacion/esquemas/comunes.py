from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Pagina(BaseModel, Generic[T]):
    elementos: list[T]
    total: int = Field(ge=0)
    pagina: int = Field(ge=1)
    tamano_pagina: int = Field(ge=1)
    paginas: int = Field(ge=0)


class MensajeRespuesta(BaseModel):
    mensaje: str


class UtilidadSalida(BaseModel):
    producto_id: int
    nombre_producto: str
    costo: float
    precio: float
    utilidad_estimada: float
    margen_utilidad: float


class ModeloORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)
