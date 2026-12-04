from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from aplicacion.esquemas.categoria import (
    CategoriaActualizar,
    CategoriaCrear,
    CategoriaSalida,
)
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_categorias import ServicioCategorias

router = APIRouter(prefix="/categorias", tags=["Categorías"])


@router.get("", response_model=list[CategoriaSalida])
def listar_categorias(bd: Session = Depends(obtener_bd)):
    return ServicioCategorias(bd).listar()


@router.post("", response_model=CategoriaSalida, status_code=201)
def registrar_categoria(
    datos: CategoriaCrear, bd: Session = Depends(obtener_bd)
):
    return ServicioCategorias(bd).crear(datos)


@router.get("/{categoria_id}", response_model=CategoriaSalida)
def consultar_categoria(categoria_id: int, bd: Session = Depends(obtener_bd)):
    return ServicioCategorias(bd).obtener(categoria_id)


@router.patch("/{categoria_id}", response_model=CategoriaSalida)
def modificar_categoria(
    categoria_id: int,
    datos: CategoriaActualizar,
    bd: Session = Depends(obtener_bd),
):
    return ServicioCategorias(bd).actualizar(categoria_id, datos)


@router.delete("/{categoria_id}", status_code=204)
def eliminar_categoria(categoria_id: int, bd: Session = Depends(obtener_bd)):
    ServicioCategorias(bd).eliminar(categoria_id)
    return None
