from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aplicacion.modelos.catalogo import Cliente
from aplicacion.utilidades.telefono import normalizar_telefono


def obtener_o_crear_cliente(
    bd: Session,
    nombre: str,
    telefono: str | None = None,
    *,
    ciudad: str | None = None,
    direccion: str | None = None,
) -> Cliente:
    """Reutiliza la clienta por teléfono (o por nombre si no hay teléfono) o la crea.

    Los datos de entrega nuevos completan la ficha sin borrar lo que ya existía.
    """
    nombre_limpio = nombre.strip()
    telefono_limpio = normalizar_telefono(telefono)

    if telefono_limpio:
        cliente = bd.scalar(select(Cliente).where(Cliente.telefono == telefono_limpio))
    else:
        cliente = bd.scalar(
            select(Cliente).where(
                Cliente.telefono.is_(None),
                func.lower(Cliente.nombre) == nombre_limpio.lower(),
            )
        )

    if cliente is None:
        cliente = Cliente(nombre=nombre_limpio, telefono=telefono_limpio)
        bd.add(cliente)
    elif nombre_limpio and cliente.nombre != nombre_limpio and telefono_limpio:
        cliente.nombre = nombre_limpio

    if ciudad and ciudad.strip():
        cliente.ciudad = ciudad.strip()
    if direccion and direccion.strip():
        cliente.direccion = direccion.strip()
    bd.flush()
    return cliente
