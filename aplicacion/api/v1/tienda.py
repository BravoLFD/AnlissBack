"""Rutas públicas que usa la tienda (sin sesión).

La tienda envía aquí el pedido en el mismo clic que abre WhatsApp. Se envía
como ``text/plain`` con ``mode: 'no-cors'`` para no depender de CORS ni de que
el servidor esté despierto: si falla, el pedido igual llega por WhatsApp y se
registra pegándolo en el panel.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from aplicacion.esquemas.venta import PedidoTiendaCrear
from aplicacion.nucleo.base_datos import obtener_bd
from aplicacion.nucleo.excepciones import ErrorDemasiadasSolicitudes, ErrorValidacion
from aplicacion.nucleo.seguridad import LimitadorAccesos, huella_token
from aplicacion.servicios.servicio_ventas import ServicioVentas

router = APIRouter(prefix="/tienda", tags=["Tienda (pública)"])

TAMANO_MAXIMO = 16 * 1024
# Por IP (uvicorn la toma de X-Forwarded-For con --proxy-headers) y un tope
# global, por si alguien rota esa cabecera para saltarse el primero.
limitador_pedidos_ip = LimitadorAccesos(maximo_intentos=10, ventana_segundos=600)
limitador_pedidos_global = LimitadorAccesos(maximo_intentos=300, ventana_segundos=3600)


def _clave_ip(request: Request) -> str:
    return huella_token(request.client.host if request.client else "desconocida")[:16]


@router.post("/pedidos", status_code=201)
async def recibir_pedido(request: Request, bd: Session = Depends(obtener_bd)):
    """Guarda el pedido de la tienda como «pendiente» (no descuenta inventario)."""
    clave = _clave_ip(request)
    if not (
        limitador_pedidos_ip.puede_intentar(clave)
        and limitador_pedidos_global.puede_intentar("global")
    ):
        raise ErrorDemasiadasSolicitudes("Demasiados pedidos seguidos. Intenta más tarde.")
    limitador_pedidos_ip.registrar_fallo(clave)
    limitador_pedidos_global.registrar_fallo("global")

    cuerpo = await request.body()
    if len(cuerpo) > TAMANO_MAXIMO:
        raise ErrorValidacion("El pedido es demasiado grande.")
    try:
        datos = PedidoTiendaCrear.model_validate_json(cuerpo or b"{}")
    except ValidationError as exc:
        primero = exc.errors()[0] if exc.errors() else {}
        raise ErrorValidacion(str(primero.get("msg", "Pedido inválido."))) from exc

    respuesta, creado = ServicioVentas(bd).crear_pedido_tienda(datos)
    return JSONResponse(respuesta.model_dump(), status_code=201 if creado else 200)
