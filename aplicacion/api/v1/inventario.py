from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.inventario import (
    EntradaMercanciaCrear,
    InventarioActualizar,
    InventarioSalida,
    MovimientoInventarioCrear,
    MovimientoInventarioSalida,
    ResultadoImportacion,
)
from aplicacion.modelos.enumeraciones import TipoMovimiento
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.servicios.servicio_inventario import ServicioInventario
from aplicacion.servicios.servicio_publicacion import publicar_si_cambia_disponibilidad
from aplicacion.utilidades.excel import (
    TAMANO_MAXIMO_IMPORTACION,
    TIPO_XLSX,
    nombre_archivo,
)

router = APIRouter(prefix="/inventario", tags=["Inventario"])


@router.get("", response_model=Pagina[InventarioSalida])
def listar_inventario(
    busqueda: str | None = Query(default=None, max_length=120),
    inventario_bajo: bool | None = None,
    orden: Literal["nombre", "cantidad_asc", "cantidad_desc"] = "nombre",
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=20, ge=1, le=100),
    bd: Session = Depends(obtener_bd),
):
    return ServicioInventario(bd).listar(
        busqueda=busqueda,
        inventario_bajo=inventario_bajo,
        orden=orden,
        pagina=pagina,
        tamano_pagina=tamano_pagina,
    )


@router.get("/exportar", response_class=Response)
def exportar_inventario(
    busqueda: str | None = Query(default=None, max_length=120),
    inventario_bajo: bool | None = None,
    bd: Session = Depends(obtener_bd),
):
    """Descarga el inventario en Excel. El archivo sirve de plantilla para importar."""
    contenido = ServicioInventario(bd).exportar_excel(
        busqueda=busqueda,
        inventario_bajo=inventario_bajo,
    )
    return Response(
        content=contenido,
        media_type=TIPO_XLSX,
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo("inventario")}"'
        },
    )


@router.post("/importar", response_model=ResultadoImportacion)
def importar_inventario(
    archivo: UploadFile = File(...),
    confirmar: bool = False,
    bd: Session = Depends(obtener_bd),
):
    """Actualiza existencias y mínimos desde Excel.

    Sin `confirmar` solo devuelve la vista previa. Con `confirmar=true` guarda
    todo en una transacción, siempre que el archivo no tenga errores.
    """
    # Endpoint síncrono (corre en el pool de hilos): leer y guardar en la BD
    # aquí no bloquea el bucle de eventos de la API.
    contenido = archivo.file.read(TAMANO_MAXIMO_IMPORTACION + 1)
    resultado = ServicioInventario(bd).importar_excel(contenido, confirmar=confirmar)
    if confirmar:
        publicar_si_cambia_disponibilidad(bd)
    return resultado


@router.get("/bajo", response_model=list[InventarioSalida])
def listar_bajo_inventario(bd: Session = Depends(obtener_bd)):
    """Devuelve los productos cuya existencia alcanzó el mínimo configurado."""
    return ServicioInventario(bd).listar_bajo_inventario()


@router.get("/movimientos", response_model=Pagina[MovimientoInventarioSalida])
def listar_movimientos(
    producto_id: int | None = Query(default=None, gt=0),
    tipo_movimiento: TipoMovimiento | None = None,
    pagina: int = Query(default=1, ge=1),
    tamano_pagina: int = Query(default=20, ge=1, le=100),
    bd: Session = Depends(obtener_bd),
):
    return ServicioInventario(bd).listar_movimientos(
        producto_id=producto_id,
        tipo_movimiento=tipo_movimiento.value if tipo_movimiento else None,
        pagina=pagina,
        tamano_pagina=tamano_pagina,
    )


@router.post(
    "/movimientos", response_model=MovimientoInventarioSalida, status_code=201
)
def registrar_movimiento(
    datos: MovimientoInventarioCrear, bd: Session = Depends(obtener_bd)
):
    """Registra una entrada o salida manual de inventario."""
    movimiento = ServicioInventario(bd).registrar_movimiento(datos)
    publicar_si_cambia_disponibilidad(bd)
    return movimiento


@router.post(
    "/entradas",
    response_model=list[MovimientoInventarioSalida],
    status_code=201,
)
def registrar_entrada_mercancia(
    datos: EntradaMercanciaCrear, bd: Session = Depends(obtener_bd)
):
    """Registra la llegada de varios productos a la vez (todo o nada)."""
    movimientos = ServicioInventario(bd).registrar_entrada_mercancia(datos)
    publicar_si_cambia_disponibilidad(bd)
    return movimientos


@router.get("/{producto_id}", response_model=InventarioSalida)
def consultar_inventario(producto_id: int, bd: Session = Depends(obtener_bd)):
    return ServicioInventario(bd).obtener(producto_id)


@router.patch("/{producto_id}", response_model=InventarioSalida)
def ajustar_inventario(
    producto_id: int,
    datos: InventarioActualizar,
    bd: Session = Depends(obtener_bd),
):
    """Ajusta existencias o el mínimo. Los cambios quedan en movimientos."""
    inventario = ServicioInventario(bd).actualizar(producto_id, datos)
    publicar_si_cambia_disponibilidad(bd)
    return inventario
