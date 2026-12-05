"""Productos tal como los ve el cliente, con sus variantes y fotos."""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.modelo import ModeloActualizar, ModeloCrear, ModeloSalida
from aplicacion.esquemas.producto import AtributosVariante, ProductoSalida
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_modelos import ServicioModelos
from aplicacion.servicios.servicio_publicacion import publicar_si_cambia_disponibilidad

router = APIRouter(prefix="/modelos", tags=["Productos"])


@router.get("", response_model=Pagina[ModeloSalida])
def listar_modelos(
    busqueda: str | None = Query(default=None, max_length=120),
    categoria_id: int | None = Query(default=None, gt=0),
    activo: bool | None = None,
    agotado: bool | None = None,
    orden: Literal["vitrina", "nombre", "recientes"] = "vitrina",
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=20, ge=1, le=100),
    bd: Session = Depends(obtener_bd),
):
    """Lista productos; la búsqueda también encuentra por SKU o color de una variante."""
    return ServicioModelos(bd).listar(
        busqueda=busqueda,
        categoria_id=categoria_id,
        activo=activo,
        agotado=agotado,
        orden=orden,
        pagina=pagina,
        tamano_pagina=tamano_pagina,
    )


@router.post("", response_model=ModeloSalida, status_code=201)
def registrar_modelo(datos: ModeloCrear, bd: Session = Depends(obtener_bd)):
    """Crea un producto y, si se envían, sus variantes en una sola transacción."""
    return ServicioModelos(bd).crear(datos)


@router.get("/{modelo_id}", response_model=ModeloSalida)
def consultar_modelo(modelo_id: int, bd: Session = Depends(obtener_bd)):
    return ServicioModelos(bd).obtener(modelo_id)


@router.patch("/{modelo_id}", response_model=ModeloSalida)
def modificar_modelo(
    modelo_id: int, datos: ModeloActualizar, bd: Session = Depends(obtener_bd)
):
    modelo = ServicioModelos(bd).actualizar(modelo_id, datos)
    if datos.activo is not None:
        # Mostrar u ocultar el producto cambia lo que la tienda tiene a la venta.
        publicar_si_cambia_disponibilidad(bd)
    return modelo


@router.post("/{modelo_id}/variantes", response_model=ProductoSalida, status_code=201)
def agregar_variante(
    modelo_id: int, datos: AtributosVariante, bd: Session = Depends(obtener_bd)
):
    variante = ServicioModelos(bd).agregar_variante(modelo_id, datos)
    if datos.existencia_inicial > 0 and datos.habilitado:
        publicar_si_cambia_disponibilidad(bd)
    return variante


@router.delete("/{modelo_id}", status_code=204)
def eliminar_modelo(modelo_id: int, bd: Session = Depends(obtener_bd)):
    ServicioModelos(bd).eliminar(modelo_id)
