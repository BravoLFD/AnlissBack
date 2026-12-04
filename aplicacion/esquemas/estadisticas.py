from datetime import date

from pydantic import Field

from aplicacion.esquemas.comunes import ModeloORM


class ResumenIngresos(ModeloORM):
    fecha_desde: date | None = None
    fecha_hasta: date | None = None
    ingresos_totales: float
    utilidad_estimada: float
    # Unidades vendidas sin costo registrado: no entran en la utilidad.
    productos_sin_costo: int = 0
    cantidad_ventas: int
    ventas_sin_cliente: int = 0
    productos_vendidos: int
    venta_promedio: float
    clientes_nuevas: int = 0


class RentabilidadProducto(ModeloORM):
    producto_id: int
    nombre: str
    categoria: str
    costo: float
    precio: float
    utilidad_unitaria: float
    margen_porcentaje: float
    existencia: int
    utilidad_potencial: float
    habilitado: bool


class ProductoMasVendido(ModeloORM):
    producto_id: int
    nombre: str
    unidades: int
    ingresos: float


class VentasDia(ModeloORM):
    fecha: date
    cantidad_ventas: int
    ingresos: float


class ResumenPanel(ModeloORM):
    resumen: ResumenIngresos
    productos_mas_vendidos: list[ProductoMasVendido]
    ventas_por_dia: list[VentasDia]
    cantidad_bajo_inventario: int = Field(ge=0)
    cantidad_productos_habilitados: int = Field(ge=0)
    cantidad_productos_agotados: int = Field(ge=0)
