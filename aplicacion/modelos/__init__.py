"""Modelos de SQLAlchemy.

La importación de este paquete registra todos los modelos en ``Base.metadata``
para que Alembic pueda generar migraciones y las pruebas crear el esquema.
"""

from aplicacion.modelos.catalogo import (
    Categoria,
    Cliente,
    DetalleVenta,
    Inventario,
    ModeloProducto,
    MovimientoInventario,
    Producto,
    Venta,
)
from aplicacion.modelos.enumeraciones import EstadoVenta, TipoMovimiento, TipoRecurso
from aplicacion.modelos.multimedia import ImagenProducto, RecursoMultimedia
from aplicacion.modelos.publicacion import Publicacion
from aplicacion.modelos.seguridad import Administrador, SesionAdministrador

__all__ = [
    "Administrador",
    "Categoria",
    "Cliente",
    "DetalleVenta",
    "EstadoVenta",
    "ImagenProducto",
    "Inventario",
    "ModeloProducto",
    "MovimientoInventario",
    "Producto",
    "Publicacion",
    "RecursoMultimedia",
    "SesionAdministrador",
    "TipoMovimiento",
    "TipoRecurso",
    "Venta",
]
