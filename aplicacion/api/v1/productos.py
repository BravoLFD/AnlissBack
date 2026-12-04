from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina, UtilidadSalida
from aplicacion.esquemas.producto import (
    ProductoActualizar,
    ProductoCrear,
    ProductoSalida,
)
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_productos import ServicioProductos

router = APIRouter(prefix="/productos", tags=["Productos"])


@router.get("", response_model=Pagina[ProductoSalida])
def listar_productos(
    busqueda: str | None = Query(default=None, max_length=120),
    categoria_id: int | None = Query(default=None, gt=0),
    habilitado: bool | None = None,
    inventario_bajo: bool | None = None,
    orden: Literal["vitrina", "nombre", "precio_asc", "precio_desc", "recientes"] = "nombre",
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=20, ge=1, le=100),
    bd: Session = Depends(obtener_bd),
):
    """Lista productos con búsqueda, filtros y ordenamiento."""
    return ServicioProductos(bd).listar(
        busqueda=busqueda,
        categoria_id=categoria_id,
        habilitado=habilitado,
        inventario_bajo=inventario_bajo,
        orden=orden,
        pagina=pagina,
        tamano_pagina=tamano_pagina,
    )


@router.post("", response_model=ProductoSalida, status_code=201)
def registrar_producto(
    datos: ProductoCrear, bd: Session = Depends(obtener_bd)
):
    """Registra un producto e inicializa su inventario en cero."""
    return ServicioProductos(bd).crear(datos)


@router.get("/{producto_id}", response_model=ProductoSalida)
def consultar_producto(producto_id: int, bd: Session = Depends(obtener_bd)):
    return ServicioProductos(bd).obtener(producto_id)


@router.patch("/{producto_id}", response_model=ProductoSalida)
def modificar_producto(
    producto_id: int,
    datos: ProductoActualizar,
    bd: Session = Depends(obtener_bd),
):
    return ServicioProductos(bd).actualizar(producto_id, datos)


@router.delete("/{producto_id}", status_code=204)
def eliminar_producto(producto_id: int, bd: Session = Depends(obtener_bd)):
    ServicioProductos(bd).eliminar(producto_id)
    return None


@router.get("/{producto_id}/utilidad", response_model=UtilidadSalida)
def consultar_utilidad(producto_id: int, bd: Session = Depends(obtener_bd)):
    """Calcula la utilidad estimada por unidad del producto."""
    return ServicioProductos(bd).utilidad(producto_id)
