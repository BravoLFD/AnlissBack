from datetime import datetime

from pydantic import Field, field_validator

from aplicacion.esquemas.comunes import ModeloORM


class CategoriaCrear(ModeloORM):
    nombre: str = Field(min_length=1, max_length=80)
    descripcion: str | None = Field(default=None, max_length=500)
    orden: int = Field(default=0, ge=0)

    @field_validator("nombre")
    @classmethod
    def limpiar_nombre(cls, valor: str) -> str:
        return valor.strip()


class CategoriaActualizar(ModeloORM):
    nombre: str | None = Field(default=None, min_length=1, max_length=80)
    descripcion: str | None = Field(default=None, max_length=500)
    orden: int | None = Field(default=None, ge=0)


class CategoriaSalida(ModeloORM):
    id: int
    nombre: str
    identificador_url: str
    descripcion: str | None = None
    orden: int = 0
    cantidad_productos: int = 0
    creado_en: datetime | None = None
