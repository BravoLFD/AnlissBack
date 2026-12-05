from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.venta import (
    EstadoPedido,
    InterpretarPedido,
    PedidoInterpretado,
    VentaAnular,
    VentaAsignarCliente,
    VentaCambiarEstado,
    VentaCrear,
    VentaSalida,
)
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_publicacion import publicar_si_cambia_disponibilidad
from aplicacion.servicios.servicio_ventas import ServicioVentas
from aplicacion.utilidades.excel import TIPO_XLSX, nombre_archivo

router = APIRouter(prefix="/ventas", tags=["Ventas"])


@router.get("", response_model=Pagina[VentaSalida])
def listar_ventas(
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    busqueda: str | None = Query(default=None, max_length=120),
    estado: EstadoPedido | None = None,
    sin_cliente: bool | None = None,
    orden: Literal["recientes", "antiguos", "total_desc"] = "recientes",
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=20, ge=1, le=100),
    bd: Session = Depends(obtener_bd),
):
    return ServicioVentas(bd).listar(
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        busqueda=busqueda,
        estado=estado,
        sin_cliente=sin_cliente,
        orden=orden,
        pagina=pagina,
        tamano_pagina=tamano_pagina,
    )


@router.get("/exportar", response_class=Response)
def exportar_ventas(
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    busqueda: str | None = Query(default=None, max_length=120),
    estado: EstadoPedido | None = None,
    orden: Literal["recientes", "antiguos", "total_desc"] = "recientes",
    bd: Session = Depends(obtener_bd),
):
    """Descarga en Excel las ventas con los mismos filtros de la lista."""
    contenido = ServicioVentas(bd).exportar_excel(
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        busqueda=busqueda,
        estado=estado,
        orden=orden,
    )
    return Response(
        content=contenido,
        media_type=TIPO_XLSX,
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo("ventas")}"'
        },
    )


@router.post("", response_model=VentaSalida, status_code=201)
def registrar_venta(datos: VentaCrear, bd: Session = Depends(obtener_bd)):
    """Registra una venta, calcula el total y descuenta inventario.

    Con ``estado: "pendiente"`` guarda el pedido sin descontar (se confirma después).

    El total y los precios unitarios se calculan en el servidor; el cliente no
    puede enviarlos. La venta y los movimientos de inventario se confirman en
    una sola transacción.
    """
    venta = ServicioVentas(bd).registrar(datos)
    publicar_si_cambia_disponibilidad(bd)
    return venta


@router.post("/interpretar-pedido", response_model=PedidoInterpretado)
def interpretar_pedido(datos: InterpretarPedido, bd: Session = Depends(obtener_bd)):
    """Lee un mensaje de pedido de WhatsApp y propone la venta (no guarda nada)."""
    return ServicioVentas(bd).interpretar_pedido(datos)


@router.patch("/{venta_id}/cliente", response_model=VentaSalida)
def asignar_cliente(
    venta_id: int, datos: VentaAsignarCliente, bd: Session = Depends(obtener_bd)
):
    """Asocia un cliente a la venta, o la deja «Sin cliente» con null."""
    return ServicioVentas(bd).asignar_cliente(venta_id, datos)


@router.patch("/{venta_id}/estado", response_model=VentaSalida)
def cambiar_estado(
    venta_id: int, datos: VentaCambiarEstado, bd: Session = Depends(obtener_bd)
):
    """Confirma, marca como enviado o cancela un pedido.

    Confirmar descuenta el inventario y cancelar un pedido confirmado lo
    devuelve, siempre dentro de una sola transacción.
    """
    venta = ServicioVentas(bd).cambiar_estado(venta_id, datos)
    publicar_si_cambia_disponibilidad(bd)
    return venta


@router.patch("/{venta_id}/anular", response_model=VentaSalida)
def anular_venta(
    venta_id: int, datos: VentaAnular, bd: Session = Depends(obtener_bd)
):
    """Cancela la venta y devuelve el stock (equivale a estado «cancelado»)."""
    venta = ServicioVentas(bd).anular(venta_id, datos)
    publicar_si_cambia_disponibilidad(bd)
    return venta


@router.get("/{venta_id}", response_model=VentaSalida)
def consultar_venta(venta_id: int, bd: Session = Depends(obtener_bd)):
    return ServicioVentas(bd).obtener(venta_id)
