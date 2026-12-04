from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator

from aplicacion.esquemas.comunes import ModeloORM

Segmento = Literal["nueva", "recurrente", "inactiva", "sin_compras"]


class ClienteBusquedaSalida(ModeloORM):
    id: int
    nombre: str
    telefono: str | None = None
    ciudad: str | None = None


class _CamposCliente(ModeloORM):
    @field_validator("nombre", "telefono", "ciudad", "direccion", "notas", check_fields=False)
    @classmethod
    def limpiar(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        return valor.strip() or None


class ClienteCrear(_CamposCliente):
    nombre: str = Field(min_length=1, max_length=160)
    telefono: str | None = Field(default=None, max_length=30)
    ciudad: str | None = Field(default=None, max_length=80)
    direccion: str | None = Field(default=None, max_length=255)
    notas: str | None = Field(default=None, max_length=2000)
    cumpleanos: date | None = None
    autoriza_marketing: bool = False


class ClienteActualizar(_CamposCliente):
    nombre: str | None = Field(default=None, min_length=1, max_length=160)
    telefono: str | None = Field(default=None, max_length=30)
    ciudad: str | None = Field(default=None, max_length=80)
    direccion: str | None = Field(default=None, max_length=255)
    notas: str | None = Field(default=None, max_length=2000)
    cumpleanos: date | None = None
    autoriza_marketing: bool | None = None


class ClienteSalida(ModeloORM):
    id: int
    nombre: str
    telefono: str | None = None
    ciudad: str | None = None
    direccion: str | None = None
    notas: str | None = None
    cumpleanos: date | None = None
    autoriza_marketing: bool = False
    creado_en: datetime | None = None
    # Métricas calculadas solo con ventas registradas (no anuladas).
    total_comprado: float = 0
    cantidad_pedidos: int = 0
    ticket_promedio: float = 0
    ultima_compra: datetime | None = None
    segmento: Segmento = "sin_compras"
