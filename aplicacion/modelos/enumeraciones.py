from enum import Enum


class TipoMovimiento(str, Enum):
    ENTRADA = "entrada"
    SALIDA = "salida"


class EstadoVenta(str, Enum):
    REGISTRADA = "registrada"
    ANULADA = "anulada"


class TipoRecurso(str, Enum):
    IMAGEN = "imagen"
    VIDEO = "video"
