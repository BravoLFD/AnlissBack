from datetime import datetime

from pydantic import Field, model_validator

from aplicacion.esquemas.comunes import ModeloORM
from aplicacion.modelos.enumeraciones import TipoMovimiento


class InventarioSalida(ModeloORM):
    id: int
    producto_id: int
    nombre_producto: str
    sku: str | None = None
    cantidad: int
    cantidad_minima: int
    inventario_bajo: bool
    actualizado_en: datetime | None = None


class InventarioActualizar(ModeloORM):
    cantidad: int | None = Field(default=None, ge=0)
    cantidad_minima: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def exigir_un_campo(self):
        if self.cantidad is None and self.cantidad_minima is None:
            raise ValueError(
                "Debes indicar la cantidad o el mínimo de existencias."
            )
        return self


class MovimientoInventarioCrear(ModeloORM):
    producto_id: int = Field(gt=0)
    tipo_movimiento: TipoMovimiento
    cantidad: int = Field(gt=0)
    motivo: str | None = Field(default=None, max_length=255)


class LineaEntrada(ModeloORM):
    producto_id: int = Field(gt=0)
    cantidad: int = Field(gt=0)


class EntradaMercanciaCrear(ModeloORM):
    """Recepción de mercancía: varias entradas en una sola operación."""

    motivo: str | None = Field(default=None, max_length=255)
    productos: list[LineaEntrada] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def rechazar_repetidos(self):
        ids = [linea.producto_id for linea in self.productos]
        if len(ids) != len(set(ids)):
            raise ValueError("No repitas el mismo producto en la entrada.")
        if self.motivo is not None:
            self.motivo = self.motivo.strip() or None
        return self


class MovimientoInventarioSalida(ModeloORM):
    id: int
    producto_id: int
    nombre_producto: str
    tipo_movimiento: TipoMovimiento
    cantidad: int
    existencia_resultante: int
    motivo: str | None = None
    venta_id: int | None = None
    creado_en: datetime


class CambioImportacion(ModeloORM):
    fila: int
    producto_id: int
    nombre_producto: str
    cantidad_actual: int
    cantidad_nueva: int
    minimo_actual: int
    minimo_nuevo: int


class ErrorImportacion(ModeloORM):
    fila: int | None = None
    mensaje: str


class ResultadoImportacion(ModeloORM):
    """Resumen de una importación de inventario desde Excel.

    Con `aplicado=False` es solo una vista previa: no se guardó nada.
    """

    filas_leidas: int
    sin_cambios: int
    cambios: list[CambioImportacion]
    errores: list[ErrorImportacion]
    aplicado: bool
