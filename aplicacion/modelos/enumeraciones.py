from enum import Enum


class TipoMovimiento(str, Enum):
    ENTRADA = "entrada"
    SALIDA = "salida"


class EstadoVenta(str, Enum):
    """Ciclo del pedido. El stock se descuenta al confirmar (dentro de una
    transacción) y se devuelve si un pedido confirmado o enviado se cancela."""

    PENDIENTE = "pendiente"
    CONFIRMADO = "confirmado"
    ENVIADO = "enviado"
    CANCELADO = "cancelado"


# Estados que ya descontaron inventario y cuentan como ingreso.
ESTADOS_CON_STOCK = (EstadoVenta.CONFIRMADO.value, EstadoVenta.ENVIADO.value)


class TipoRecurso(str, Enum):
    IMAGEN = "imagen"
    VIDEO = "video"
