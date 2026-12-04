"""Gestión de clientas: ficha, métricas de compra, segmentos y exportación."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aplicacion.esquemas.cliente import (
    ClienteActualizar,
    ClienteBusquedaSalida,
    ClienteCrear,
    ClienteSalida,
)
from aplicacion.esquemas.comunes import Pagina
from aplicacion.modelos.catalogo import Cliente, Venta
from aplicacion.modelos.enumeraciones import EstadoVenta
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado
from aplicacion.utilidades.excel import (
    FORMATO_ENTERO,
    FORMATO_FECHA_HORA,
    FORMATO_MONEDA,
    Columna,
    agregar_hoja,
    fecha_local,
    libro_a_bytes,
)
from aplicacion.utilidades.paginacion import calcular_paginas
from aplicacion.utilidades.telefono import normalizar_telefono

LIMITE_MAXIMO = 20
DIAS_INACTIVA = 90
NOMBRES_SEGMENTO = {
    "nueva": "Nueva",
    "recurrente": "Recurrente",
    "inactiva": "Inactiva",
    "sin_compras": "Sin compras",
}
COLUMNAS_CLIENTES = [
    Columna("Nombre", 28),
    Columna("Teléfono", 15),
    Columna("Ciudad", 16),
    Columna("Dirección", 30),
    Columna("Pedidos", 10, FORMATO_ENTERO),
    Columna("Total comprado", 16, FORMATO_MONEDA),
    Columna("Última compra", 17, FORMATO_FECHA_HORA),
    Columna("Segmento", 13),
    Columna("Autoriza novedades", 12),
    Columna("Notas", 34),
]


def _patron(texto: str) -> str:
    """Escapa los comodines para que la búsqueda sea literal."""
    escapado = texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escapado}%"


def _como_utc(valor: datetime | None) -> datetime | None:
    if valor is None:
        return None
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


class ServicioClientes:
    def __init__(self, bd: Session) -> None:
        self.bd = bd

    # Consultas -----------------------------------------------------------
    @staticmethod
    def _metricas():
        return (
            select(
                Venta.cliente_id.label("cliente_id"),
                func.count(Venta.id).label("pedidos"),
                func.coalesce(func.sum(Venta.total), 0).label("total"),
                func.max(Venta.creado_en).label("ultima"),
            )
            .where(Venta.estado == EstadoVenta.REGISTRADA.value, Venta.cliente_id.is_not(None))
            .group_by(Venta.cliente_id)
            .subquery()
        )

    def _consulta(
        self, *, busqueda: str | None, segmento: str | None, solo_marketing: bool
    ) -> tuple[Select, object]:
        m = self._metricas()
        consulta = select(Cliente, m.c.pedidos, m.c.total, m.c.ultima).outerjoin(
            m, m.c.cliente_id == Cliente.id
        )
        condiciones = []
        termino = (busqueda or "").strip()
        if termino:
            opciones = [
                Cliente.nombre.ilike(_patron(termino), escape="\\"),
                Cliente.telefono.ilike(_patron(termino), escape="\\"),
                Cliente.ciudad.ilike(_patron(termino), escape="\\"),
            ]
            digitos = normalizar_telefono(termino)
            if digitos:
                opciones.append(Cliente.telefono.ilike(_patron(digitos), escape="\\"))
            condiciones.append(or_(*opciones))
        corte = datetime.now(timezone.utc) - timedelta(days=DIAS_INACTIVA)
        if segmento == "sin_compras":
            condiciones.append(m.c.pedidos.is_(None))
        elif segmento == "inactiva":
            condiciones.append(m.c.ultima < corte)
        elif segmento == "recurrente":
            condiciones += [m.c.pedidos >= 2, m.c.ultima >= corte]
        elif segmento == "nueva":
            condiciones += [m.c.pedidos == 1, m.c.ultima >= corte]
        if solo_marketing:
            condiciones.append(Cliente.autoriza_marketing.is_(True))
        if condiciones:
            consulta = consulta.where(*condiciones)
        return consulta, m

    @staticmethod
    def _serializar(cliente: Cliente, pedidos, total, ultima) -> ClienteSalida:
        pedidos = int(pedidos or 0)
        total = float(total or 0)
        ultima = _como_utc(ultima)
        if not pedidos:
            segmento = "sin_compras"
        elif ultima and ultima < datetime.now(timezone.utc) - timedelta(days=DIAS_INACTIVA):
            segmento = "inactiva"
        elif pedidos >= 2:
            segmento = "recurrente"
        else:
            segmento = "nueva"
        salida = ClienteSalida.model_validate(cliente)
        return salida.model_copy(
            update={
                "cantidad_pedidos": pedidos,
                "total_comprado": round(total, 2),
                "ticket_promedio": round(total / pedidos, 2) if pedidos else 0,
                "ultima_compra": ultima,
                "segmento": segmento,
            }
        )

    def listar(
        self,
        *,
        busqueda: str | None = None,
        segmento: str | None = None,
        solo_marketing: bool = False,
        orden: str = "nombre",
        pagina: int = 1,
        tamano_pagina: int = 20,
    ) -> Pagina[ClienteSalida]:
        consulta, m = self._consulta(
            busqueda=busqueda, segmento=segmento, solo_marketing=solo_marketing
        )
        total = int(
            self.bd.scalar(select(func.count()).select_from(consulta.subquery())) or 0
        )
        if orden == "total_desc":
            consulta = consulta.order_by(func.coalesce(m.c.total, 0).desc(), Cliente.id)
        elif orden == "ultima_compra":
            consulta = consulta.order_by(m.c.ultima.desc().nulls_last(), Cliente.id)
        elif orden == "recientes":
            consulta = consulta.order_by(Cliente.creado_en.desc(), Cliente.id.desc())
        else:
            consulta = consulta.order_by(func.lower(Cliente.nombre), Cliente.id)
        filas = self.bd.execute(
            consulta.offset((pagina - 1) * tamano_pagina).limit(tamano_pagina)
        ).all()
        return Pagina[ClienteSalida](
            elementos=[self._serializar(*fila) for fila in filas],
            total=total,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            paginas=calcular_paginas(total, tamano_pagina),
        )

    def buscar(self, busqueda: str, limite: int = 10) -> list[ClienteBusquedaSalida]:
        termino = (busqueda or "").strip()
        if not termino:
            return []
        tope = min(max(int(limite), 1), LIMITE_MAXIMO)
        condiciones = [
            Cliente.nombre.ilike(_patron(termino), escape="\\"),
            Cliente.telefono.ilike(_patron(termino), escape="\\"),
        ]
        digitos = normalizar_telefono(termino)
        if digitos:
            condiciones.append(Cliente.telefono.ilike(_patron(digitos), escape="\\"))
        clientes = self.bd.scalars(
            select(Cliente)
            .where(or_(*condiciones))
            .order_by(func.lower(Cliente.nombre), Cliente.id)
            .limit(tope)
        ).all()
        return [ClienteBusquedaSalida.model_validate(c) for c in clientes]

    def obtener(self, cliente_id: int) -> ClienteSalida:
        consulta, m = self._consulta(busqueda=None, segmento=None, solo_marketing=False)
        fila = self.bd.execute(consulta.where(Cliente.id == cliente_id)).first()
        if fila is None:
            raise ErrorNoEncontrado("Clienta no encontrada.")
        return self._serializar(*fila)

    # Escritura -----------------------------------------------------------
    def _validar_telefono(self, telefono: str | None, excluir_id: int | None = None) -> str | None:
        normalizado = normalizar_telefono(telefono)
        if normalizado:
            existente = self.bd.scalar(select(Cliente).where(Cliente.telefono == normalizado))
            if existente is not None and existente.id != excluir_id:
                raise ErrorConflicto(
                    f"Ya existe una clienta con ese teléfono: {existente.nombre}."
                )
        return normalizado

    def crear(self, datos: ClienteCrear) -> ClienteSalida:
        valores = datos.model_dump()
        valores["telefono"] = self._validar_telefono(datos.telefono)
        cliente = Cliente(**valores)
        self.bd.add(cliente)
        try:
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible registrar la clienta.") from exc
        return self.obtener(cliente.id)

    def actualizar(self, cliente_id: int, datos: ClienteActualizar) -> ClienteSalida:
        cliente = self.bd.get(Cliente, cliente_id)
        if cliente is None:
            raise ErrorNoEncontrado("Clienta no encontrada.")
        cambios = datos.model_dump(exclude_unset=True)
        if "telefono" in cambios:
            cambios["telefono"] = self._validar_telefono(cambios["telefono"], cliente.id)
        if "nombre" in cambios and not cambios["nombre"]:
            cambios.pop("nombre")
        for campo, valor in cambios.items():
            setattr(cliente, campo, valor)
        try:
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible actualizar la clienta.") from exc
        return self.obtener(cliente.id)

    def eliminar(self, cliente_id: int) -> None:
        cliente = self.bd.get(Cliente, cliente_id)
        if cliente is None:
            raise ErrorNoEncontrado("Clienta no encontrada.")
        tiene_ventas = self.bd.scalar(
            select(func.count(Venta.id)).where(Venta.cliente_id == cliente_id)
        )
        if tiene_ventas:
            raise ErrorConflicto(
                "No puedes eliminar una clienta con ventas registradas. "
                "Puedes editar sus datos o quitarle la autorización de novedades."
            )
        self.bd.delete(cliente)
        self.bd.commit()

    # Excel ---------------------------------------------------------------
    def exportar_excel(
        self, *, busqueda: str | None = None, segmento: str | None = None, solo_marketing: bool = False
    ) -> bytes:
        from openpyxl import Workbook

        pagina = self.listar(
            busqueda=busqueda,
            segmento=segmento,
            solo_marketing=solo_marketing,
            pagina=1,
            tamano_pagina=20000,
        )
        libro = Workbook()
        agregar_hoja(
            libro,
            "Clientas",
            COLUMNAS_CLIENTES,
            (
                [
                    c.nombre,
                    c.telefono or "",
                    c.ciudad or "",
                    c.direccion or "",
                    c.cantidad_pedidos,
                    c.total_comprado,
                    fecha_local(c.ultima_compra),
                    NOMBRES_SEGMENTO[c.segmento],
                    "Sí" if c.autoriza_marketing else "No",
                    c.notas or "",
                ]
                for c in pagina.elementos
            ),
            primera=True,
        )
        return libro_a_bytes(libro)
