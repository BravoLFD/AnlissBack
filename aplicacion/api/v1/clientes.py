from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from aplicacion.esquemas.cliente import (
    ClienteActualizar,
    ClienteBusquedaSalida,
    ClienteCrear,
    ClienteSalida,
    Segmento,
)
from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.venta import VentaSalida
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_clientes import LIMITE_MAXIMO, ServicioClientes
from aplicacion.servicios.servicio_ventas import ServicioVentas
from aplicacion.utilidades.excel import TIPO_XLSX, nombre_archivo

router = APIRouter(prefix="/clientes", tags=["Clientes"])


@router.get("", response_model=Pagina[ClienteSalida])
def listar_clientes(
    busqueda: str | None = Query(default=None, max_length=160),
    segmento: Segmento | None = None,
    solo_marketing: bool = False,
    orden: Literal["nombre", "recientes", "total_desc", "ultima_compra"] = "nombre",
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=20, ge=1, le=100),
    bd: Session = Depends(obtener_bd),
):
    return ServicioClientes(bd).listar(
        busqueda=busqueda,
        segmento=segmento,
        solo_marketing=solo_marketing,
        orden=orden,
        pagina=pagina,
        tamano_pagina=tamano_pagina,
    )


@router.get("/buscar", response_model=list[ClienteBusquedaSalida])
def buscar_clientes(
    busqueda: str = Query(default="", max_length=160),
    limite: int = Query(default=10, ge=1, le=LIMITE_MAXIMO),
    bd: Session = Depends(obtener_bd),
):
    """Búsqueda rápida por nombre o teléfono para el formulario de ventas."""
    return ServicioClientes(bd).buscar(busqueda=busqueda, limite=limite)


@router.get("/exportar", response_class=Response)
def exportar_clientes(
    busqueda: str | None = Query(default=None, max_length=160),
    segmento: Segmento | None = None,
    solo_marketing: bool = False,
    bd: Session = Depends(obtener_bd),
):
    contenido = ServicioClientes(bd).exportar_excel(
        busqueda=busqueda, segmento=segmento, solo_marketing=solo_marketing
    )
    return Response(
        content=contenido,
        media_type=TIPO_XLSX,
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo("clientas")}"'
        },
    )


@router.post("", response_model=ClienteSalida, status_code=201)
def registrar_cliente(datos: ClienteCrear, bd: Session = Depends(obtener_bd)):
    return ServicioClientes(bd).crear(datos)


@router.get("/{cliente_id}", response_model=ClienteSalida)
def consultar_cliente(cliente_id: int, bd: Session = Depends(obtener_bd)):
    return ServicioClientes(bd).obtener(cliente_id)


@router.get("/{cliente_id}/ventas", response_model=Pagina[VentaSalida])
def ventas_de_cliente(
    cliente_id: int,
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=10, ge=1, le=50),
    bd: Session = Depends(obtener_bd),
):
    ServicioClientes(bd).obtener(cliente_id)
    return ServicioVentas(bd).listar_por_cliente(
        cliente_id, pagina=pagina, tamano_pagina=tamano_pagina
    )


@router.patch("/{cliente_id}", response_model=ClienteSalida)
def modificar_cliente(
    cliente_id: int, datos: ClienteActualizar, bd: Session = Depends(obtener_bd)
):
    return ServicioClientes(bd).actualizar(cliente_id, datos)


@router.delete("/{cliente_id}", status_code=204)
def eliminar_cliente(cliente_id: int, bd: Session = Depends(obtener_bd)):
    ServicioClientes(bd).eliminar(cliente_id)
    return None
