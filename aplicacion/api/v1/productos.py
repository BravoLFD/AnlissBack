"""Variantes (SKU). Cada una pertenece a un producto de ``/modelos``."""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina, UtilidadSalida
from aplicacion.esquemas.producto import (
    ProductoActualizar,
    ProductoCrear,
    ProductoRapido,
    ProductoSalida,
)
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_productos import ServicioProductos
from aplicacion.servicios.servicio_publicacion import publicar_si_cambia_disponibilidad

router = APIRouter(prefix="/productos", tags=["Variantes"])

OrdenVariantes = Literal[
    "vitrina",
    "nombre",
    "sku",
    "precio_asc",
    "precio_desc",
    "existencia_asc",
    "existencia_desc",
    "recientes",
]


@router.get("", response_model=Pagina[ProductoSalida])
def listar_productos(
    busqueda: str | None = Query(default=None, max_length=120),
    categoria_id: int | None = Query(default=None, gt=0),
    modelo_id: int | None = Query(default=None, gt=0),
    habilitado: bool | None = None,
    inventario_bajo: bool | None = None,
    orden: OrdenVariantes = "nombre",
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=20, ge=1, le=100),
    bd: Session = Depends(obtener_bd),
):
    """Lista variantes; la búsqueda cubre nombre, SKU, color, material y estilo."""
    return ServicioProductos(bd).listar(
        busqueda=busqueda,
        categoria_id=categoria_id,
        modelo_id=modelo_id,
        habilitado=habilitado,
        inventario_bajo=inventario_bajo,
        orden=orden,
        pagina=pagina,
        tamano_pagina=tamano_pagina,
    )


@router.post("", response_model=ProductoSalida, status_code=201)
def registrar_producto(datos: ProductoCrear, bd: Session = Depends(obtener_bd)):
    """Registra una variante (y su producto, si no se indica ``modelo_id``)."""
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
    producto = ServicioProductos(bd).actualizar(producto_id, datos)
    if datos.habilitado is not None:
        publicar_si_cambia_disponibilidad(bd)
    return producto


@router.patch("/{producto_id}/rapido", response_model=ProductoSalida)
def editar_rapido(
    producto_id: int,
    datos: ProductoRapido,
    bd: Session = Depends(obtener_bd),
):
    """Cambia precio, existencias o visibilidad desde la lista de variantes."""
    producto = ServicioProductos(bd).editar_rapido(producto_id, datos)
    if datos.existencia is not None or datos.habilitado is not None:
        publicar_si_cambia_disponibilidad(bd)
    return producto


@router.delete("/{producto_id}", status_code=204)
def eliminar_producto(producto_id: int, bd: Session = Depends(obtener_bd)):
    ServicioProductos(bd).eliminar(producto_id)


@router.get("/{producto_id}/utilidad", response_model=UtilidadSalida)
def consultar_utilidad(producto_id: int, bd: Session = Depends(obtener_bd)):
    """Calcula la utilidad estimada por unidad de la variante."""
    return ServicioProductos(bd).utilidad(producto_id)
