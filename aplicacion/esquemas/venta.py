from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from aplicacion.esquemas.comunes import ModeloORM


class DetalleVentaCrear(ModeloORM):
    producto_id: int = Field(gt=0)
    cantidad: int = Field(gt=0)


class VentaCrear(ModeloORM):
    # El cliente es opcional: una venta puede registrarse «Sin cliente».
    # Se asocia una clienta existente con `cliente_id` o se crea/reutiliza una
    # con nombre y teléfono (el teléfono es la clave para no duplicarla).
    cliente_id: int | None = Field(default=None, gt=0)
    nombre_cliente: str | None = Field(default=None, max_length=160)
    telefono_cliente: str | None = Field(default=None, max_length=30)
    ciudad_cliente: str | None = Field(default=None, max_length=80)
    direccion_cliente: str | None = Field(default=None, max_length=255)
    codigo_pedido: str | None = Field(default=None, max_length=20)
    detalles: list[DetalleVentaCrear] = Field(min_length=1)
    notas: str | None = Field(default=None, max_length=1000)

    @field_validator("codigo_pedido")
    @classmethod
    def normalizar_codigo(cls, valor: str | None) -> str | None:
        return valor.strip().upper() or None if isinstance(valor, str) else valor

    @field_validator("nombre_cliente", "telefono_cliente", "ciudad_cliente", "direccion_cliente")
    @classmethod
    def limpiar_texto_opcional(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        return valor.strip() or None

    @model_validator(mode="after")
    def exigir_nombre_con_telefono(self):
        if self.telefono_cliente and not self.nombre_cliente:
            raise ValueError("Indica el nombre del cliente junto con su teléfono.")
        return self

    @field_validator("detalles")
    @classmethod
    def rechazar_productos_duplicados(cls, detalles: list[DetalleVentaCrear]):
        ids = [detalle.producto_id for detalle in detalles]
        if len(ids) != len(set(ids)):
            raise ValueError("No repitas el mismo producto en una venta.")
        return detalles


class VentaAnular(ModeloORM):
    motivo: str = Field(min_length=3, max_length=255)

    @field_validator("motivo")
    @classmethod
    def limpiar_motivo(cls, valor: str) -> str:
        motivo = valor.strip()
        if len(motivo) < 3:
            raise ValueError("El motivo debe tener al menos 3 caracteres.")
        return motivo


class VentaAsignarCliente(ModeloORM):
    """Asocia (o quita, con null) la clienta de una venta ya registrada."""

    cliente_id: int | None = Field(default=None, gt=0)


class ClienteSalida(ModeloORM):
    id: int
    nombre: str
    telefono: str | None = None


class InterpretarPedido(ModeloORM):
    mensaje: str = Field(min_length=10, max_length=8000)
    telefono: str | None = Field(default=None, max_length=30)


class LineaPedidoInterpretada(ModeloORM):
    cantidad: int
    nombre_mensaje: str
    referencia: str | None = None
    precio_mensaje: int | None = None
    producto_id: int | None = None
    nombre_producto: str | None = None
    precio_actual: float | None = None
    existencia: int | None = None
    advertencia: str | None = None


class PedidoInterpretado(ModeloORM):
    codigo_pedido: str | None = None
    venta_existente_id: int | None = None
    nombre: str | None = None
    telefono: str | None = None
    ciudad: str | None = None
    direccion: str | None = None
    observaciones: str | None = None
    total_estimado: int | None = None
    cliente_existente: ClienteSalida | None = None
    lineas: list[LineaPedidoInterpretada]
    advertencias: list[str] = Field(default_factory=list)


class DetalleVentaSalida(ModeloORM):
    id: int
    producto_id: int
    nombre_producto: str
    cantidad: int
    precio_unitario: float
    costo_unitario: float
    subtotal: float


class VentaSalida(ModeloORM):
    id: int
    cliente: ClienteSalida | None = None
    codigo_pedido: str | None = None
    total: float
    notas: str | None = None
    estado: Literal["registrada", "anulada"] = "registrada"
    anulada_en: datetime | None = None
    motivo_anulacion: str | None = None
    total_unidades: int
    detalles: list[DetalleVentaSalida]
    creado_en: datetime
