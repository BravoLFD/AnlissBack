"""Lectura del mensaje de pedido que la tienda arma para WhatsApp.

El formato lo genera ``tienda/js/cart.js`` (``buildWhatsAppMessage``). El lector
es tolerante: acepta mensajes viejos sin código ni referencias, emojis, negritas
de WhatsApp (*texto*) y cambios de espacios que introduce el copiado.
"""

import re
from dataclasses import dataclass, field

RE_CODIGO = re.compile(r"\bANL-[A-Z0-9]{4,8}\b", re.IGNORECASE)
RE_ITEM = re.compile(r"^\s*[•\-\*·]\s*(\d{1,3})\s*[×xX]\s*(.+?)\s*$")
# «SKU: NEC-L-GRP» (mensajes nuevos) o «Ref: nec-aura-lino» (mensajes anteriores).
RE_REF = re.compile(
    r"^\s*(?:SKU|Ref(?:erencia)?)\s*:\s*([a-z0-9][a-z0-9._\-]*)\s*$", re.IGNORECASE
)
RE_PRECIO = re.compile(r"^\s*Precio unitario\s*:\s*\$?\s*([\d\.\,]+)", re.IGNORECASE)
RE_TOTAL = re.compile(r"Total estimado\s*:?\**\s*\$?\s*([\d\.\,]+)", re.IGNORECASE)
RE_CAMPO = re.compile(
    r"^\s*[•\-\*·]?\s*(Nombre|Ciudad|Direcci[oó]n|Observaciones|Tel[eé]fono|Celular)\s*:\s*(.*?)\s*$",
    re.IGNORECASE,
)
POR_CONFIRMAR = {"por confirmar", "", "-"}


def _numero(texto: str) -> int | None:
    digitos = re.sub(r"\D", "", texto or "")
    return int(digitos) if digitos else None


@dataclass
class ItemPedido:
    cantidad: int
    nombre: str
    referencia: str | None = None
    precio_unitario: int | None = None


@dataclass
class PedidoLeido:
    codigo: str | None = None
    nombre: str | None = None
    telefono: str | None = None
    ciudad: str | None = None
    direccion: str | None = None
    observaciones: str | None = None
    total_estimado: int | None = None
    items: list[ItemPedido] = field(default_factory=list)


def leer_pedido(mensaje: str) -> PedidoLeido:
    texto = (mensaje or "").replace("\r\n", "\n").replace("*", "")
    pedido = PedidoLeido()

    if coincidencia := RE_CODIGO.search(texto):
        pedido.codigo = coincidencia.group(0).upper()
    if coincidencia := RE_TOTAL.search(texto):
        pedido.total_estimado = _numero(coincidencia.group(1))

    actual: ItemPedido | None = None
    for linea in texto.split("\n"):
        if coincidencia := RE_CAMPO.match(linea):
            clave = coincidencia.group(1).lower()
            valor = coincidencia.group(2).strip()
            if valor.lower() in POR_CONFIRMAR:
                valor = ""
            if clave == "nombre":
                pedido.nombre = valor or None
            elif clave == "ciudad":
                pedido.ciudad = valor or None
            elif clave.startswith("direcci"):
                pedido.direccion = valor or None
            elif clave == "observaciones":
                pedido.observaciones = valor or None
            else:
                pedido.telefono = valor or None
            actual = None
            continue
        if coincidencia := RE_ITEM.match(linea):
            actual = ItemPedido(cantidad=int(coincidencia.group(1)), nombre=coincidencia.group(2).strip())
            pedido.items.append(actual)
            continue
        if actual is not None:
            if coincidencia := RE_REF.match(linea):
                actual.referencia = coincidencia.group(1)
            elif coincidencia := RE_PRECIO.match(linea):
                actual.precio_unitario = _numero(coincidencia.group(1))
    return pedido
