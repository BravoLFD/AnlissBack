import re
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from aplicacion.esquemas.comunes import ModeloORM

EstadoPedido = Literal["pendiente", "confirmado", "enviado", "cancelado"]
MetodoPago = Literal["efectivo", "transferencia"]
RE_CODIGO_PEDIDO = re.compile(r"^ANL-[A-Z0-9]{4,8}$")


class DetalleVentaCrear(ModeloORM):
    producto_id: int = Field(gt=0)
    cantidad: int = Field(gt=0)


class VentaCrear(ModeloORM):
    # El cliente es opcional: una venta puede registrarse «Sin cliente».
    # Se asocia un cliente existente con `cliente_id` o se crea/reutiliza uno
    # con nombre y teléfono (el teléfono es la clave para no duplicarla).
    cliente_id: int | None = Field(default=None, gt=0)
    nombre_cliente: str | None = Field(default=None, max_length=160)
    telefono_cliente: str | None = Field(default=None, max_length=30)
    ciudad_cliente: str | None = Field(default=None, max_length=80)
    direccion_cliente: str | None = Field(default=None, max_length=255)
    codigo_pedido: str | None = Field(default=None, max_length=20)
    detalles: list[DetalleVentaCrear] = Field(min_length=1)
    notas: str | None = Field(default=None, max_length=1000)
    metodo_pago: MetodoPago | None = None
    # «confirmado» descuenta el inventario al guardar (comportamiento de
    # siempre); «pendiente» lo deja apartado para confirmarlo después.
    estado: Literal["confirmado", "pendiente"] = "confirmado"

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


class VentaCambiarEstado(ModeloORM):
    """Cambio de estado de un pedido.

    - pendiente → confirmado: descuenta el inventario (falla si no alcanza).
    - confirmado → enviado, y enviado → confirmado para deshacer.
    - cualquiera → cancelado: si ya había descontado, devuelve el inventario
      y pide un motivo.
    Al confirmar se puede asociar el cliente si el pedido no lo tiene.
    """

    estado: Literal["confirmado", "enviado", "cancelado"]
    motivo: str | None = Field(default=None, max_length=255)
    cliente_id: int | None = Field(default=None, gt=0)
    nombre_cliente: str | None = Field(default=None, max_length=160)
    telefono_cliente: str | None = Field(default=None, max_length=30)
    # Al confirmar un pedido de la tienda se anota cómo pagó.
    metodo_pago: MetodoPago | None = None

    @field_validator("motivo", "nombre_cliente", "telefono_cliente")
    @classmethod
    def limpiar_texto_opcional(cls, valor: str | None) -> str | None:
        return valor.strip() or None if isinstance(valor, str) else valor


class ItemPedidoTienda(ModeloORM):
    sku: str = Field(min_length=1, max_length=40)
    cantidad: int = Field(ge=1, le=99)

    @field_validator("sku")
    @classmethod
    def normalizar_sku(cls, valor: str) -> str:
        return valor.strip().upper()


class PedidoTiendaCrear(ModeloORM):
    """Pedido que la tienda envía al abrir WhatsApp (queda «pendiente»).

    Los precios no se reciben: se calculan en el servidor con el SKU.
    """

    codigo: str = Field(min_length=6, max_length=20)
    items: list[ItemPedidoTienda] = Field(min_length=1, max_length=30)
    nombre: str | None = Field(default=None, max_length=160)
    ciudad: str | None = Field(default=None, max_length=80)
    direccion: str | None = Field(default=None, max_length=255)
    observaciones: str | None = Field(default=None, max_length=500)

    @field_validator("codigo")
    @classmethod
    def validar_codigo(cls, valor: str) -> str:
        codigo = valor.strip().upper()
        if not RE_CODIGO_PEDIDO.match(codigo):
            raise ValueError("Código de pedido inválido.")
        return codigo

    @field_validator("nombre", "ciudad", "direccion", "observaciones")
    @classmethod
    def limpiar_texto_opcional(cls, valor: str | None) -> str | None:
        return valor.strip() or None if isinstance(valor, str) else valor

    @field_validator("items")
    @classmethod
    def unir_repetidos(cls, items: list[ItemPedidoTienda]) -> list[ItemPedidoTienda]:
        cantidades: dict[str, int] = {}
        for item in items:
            cantidades[item.sku] = min(cantidades.get(item.sku, 0) + item.cantidad, 99)
        return [ItemPedidoTienda(sku=sku, cantidad=c) for sku, c in cantidades.items()]


class PedidoTiendaRespuesta(ModeloORM):
    codigo: str
    estado: EstadoPedido
    total: float


class VentaAsignarCliente(ModeloORM):
    """Asocia (o quita, con null) el cliente de una venta ya registrada."""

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
    sku: str | None = None
    precio_mensaje: int | None = None
    producto_id: int | None = None
    nombre_producto: str | None = None
    precio_actual: float | None = None
    existencia: int | None = None
    advertencia: str | None = None


class PedidoInterpretado(ModeloORM):
    codigo_pedido: str | None = None
    venta_existente_id: int | None = None
    venta_existente_estado: EstadoPedido | None = None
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
    sku: str | None = None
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
    metodo_pago: MetodoPago | None = None
    estado: EstadoPedido = "confirmado"
    confirmada_en: datetime | None = None
    enviada_en: datetime | None = None
    # Fecha y motivo de cancelación (nombres heredados de «anular»).
    anulada_en: datetime | None = None
    motivo_anulacion: str | None = None
    total_unidades: int
    detalles: list[DetalleVentaSalida]
    creado_en: datetime
