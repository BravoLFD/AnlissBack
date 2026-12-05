from datetime import datetime, timezone
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.venta import (
    ClienteSalida,
    DetalleVentaCrear,
    InterpretarPedido,
    LineaPedidoInterpretada,
    PedidoInterpretado,
    PedidoTiendaCrear,
    PedidoTiendaRespuesta,
    VentaAnular,
    VentaAsignarCliente,
    VentaCambiarEstado,
    VentaCrear,
    VentaSalida,
)
from aplicacion.modelos.catalogo import (
    Cliente,
    DetalleVenta,
    MovimientoInventario,
    Producto,
    Venta,
)
from aplicacion.modelos.enumeraciones import ESTADOS_CON_STOCK, EstadoVenta, TipoMovimiento
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado, ErrorValidacion
from aplicacion.repositorios.repositorio_inventario import RepositorioInventario
from aplicacion.repositorios.repositorio_ventas import RepositorioVentas
from aplicacion.utilidades.clientes import obtener_o_crear_cliente
from aplicacion.utilidades.dinero import a_dinero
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
from aplicacion.utilidades.pedido_whatsapp import leer_pedido
from aplicacion.utilidades.telefono import normalizar_telefono

MAXIMO_FILAS_EXPORTACION = 20000

COLUMNAS_VENTAS = [
    Columna("N.º venta", 10),
    Columna("Pedido", 12),
    Columna("Fecha", 17, FORMATO_FECHA_HORA),
    Columna("Cliente", 26),
    Columna("Teléfono", 15),
    Columna("Unidades", 10, FORMATO_ENTERO),
    Columna("Total", 14, FORMATO_MONEDA),
    Columna("Estado", 12),
    Columna("Pago", 14),
    Columna("Motivo de cancelación", 30),
    Columna("Notas", 34),
]
COLUMNAS_PRODUCTOS_VENDIDOS = [
    Columna("N.º venta", 10),
    Columna("Fecha", 17, FORMATO_FECHA_HORA),
    Columna("Estado", 12),
    Columna("Producto", 34),
    Columna("Cantidad", 10, FORMATO_ENTERO),
    Columna("Precio unitario", 15, FORMATO_MONEDA),
    Columna("Subtotal", 14, FORMATO_MONEDA),
    Columna("Costo unitario", 15, FORMATO_MONEDA),
    Columna("Ganancia", 14, FORMATO_MONEDA),
    Columna("SKU", 16),
]

ETIQUETAS_ESTADO = {
    EstadoVenta.PENDIENTE.value: "Pendiente",
    EstadoVenta.CONFIRMADO.value: "Confirmado",
    EstadoVenta.ENVIADO.value: "Enviado",
    EstadoVenta.CANCELADO.value: "Cancelado",
}
ETIQUETAS_PAGO = {"efectivo": "Efectivo", "transferencia": "Transferencia"}
# Cambios de estado permitidos. «enviado → confirmado» deshace un envío
# marcado por error; un pedido cancelado ya no cambia.
TRANSICIONES = {
    EstadoVenta.PENDIENTE.value: {EstadoVenta.CONFIRMADO.value, EstadoVenta.CANCELADO.value},
    EstadoVenta.CONFIRMADO.value: {EstadoVenta.ENVIADO.value, EstadoVenta.CANCELADO.value},
    EstadoVenta.ENVIADO.value: {EstadoVenta.CONFIRMADO.value, EstadoVenta.CANCELADO.value},
    EstadoVenta.CANCELADO.value: set(),
}
NOTA_PEDIDO_TIENDA = "Pedido enviado desde la tienda web."


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


class ServicioVentas:
    def __init__(self, bd: Session) -> None:
        self.bd = bd
        self.ventas = RepositorioVentas(bd)
        self.inventario = RepositorioInventario(bd)

    def obtener(self, venta_id: int) -> VentaSalida:
        venta = self.ventas.obtener(venta_id)
        if venta is None:
            raise ErrorNoEncontrado("Venta no encontrada.")
        return VentaSalida.model_validate(venta)

    def listar(
        self,
        *,
        fecha_desde=None,
        fecha_hasta=None,
        busqueda: str | None = None,
        estado: str | None = None,
        sin_cliente: bool | None = None,
        pagina: int = 1,
        tamano_pagina: int = 20,
        orden: str = "recientes",
    ) -> Pagina[VentaSalida]:
        elementos, total = self.ventas.listar(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            busqueda=busqueda,
            estado=estado,
            sin_cliente=sin_cliente,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            orden=orden,
        )
        return Pagina[VentaSalida](
            elementos=[VentaSalida.model_validate(item) for item in elementos],
            total=total,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            paginas=calcular_paginas(total, tamano_pagina),
        )

    def listar_por_cliente(
        self, cliente_id: int, *, pagina: int = 1, tamano_pagina: int = 10
    ) -> Pagina[VentaSalida]:
        elementos, total = self.ventas.listar(
            cliente_id=cliente_id, pagina=pagina, tamano_pagina=tamano_pagina
        )
        return Pagina[VentaSalida](
            elementos=[VentaSalida.model_validate(item) for item in elementos],
            total=total,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            paginas=calcular_paginas(total, tamano_pagina),
        )

    def exportar_excel(
        self,
        *,
        fecha_desde=None,
        fecha_hasta=None,
        busqueda: str | None = None,
        estado: str | None = None,
        orden: str = "recientes",
    ) -> bytes:
        """Libro con resumen, ventas, productos vendidos y servicios del periodo."""
        ventas, _ = self.ventas.listar(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            busqueda=busqueda,
            estado=estado,
            pagina=1,
            tamano_pagina=MAXIMO_FILAS_EXPORTACION,
            orden=orden,
        )

        def es_registrada(venta) -> bool:
            return venta.estado in ESTADOS_CON_STOCK

        registradas = [venta for venta in ventas if es_registrada(venta)]
        pendientes = sum(1 for v in ventas if v.estado == EstadoVenta.PENDIENTE.value)
        ingresos_productos = sum(float(venta.total) for venta in registradas)
        ganancia = sum(
            float(detalle.subtotal) - float(detalle.costo_unitario) * detalle.cantidad
            for venta in registradas
            for detalle in venta.detalles
        )

        libro = Workbook()
        periodo = " – ".join(
            fecha.strftime("%d/%m/%Y") for fecha in (fecha_desde, fecha_hasta) if fecha
        ) or "Todo el historial"
        resumen = agregar_hoja(
            libro,
            "Resumen",
            [Columna("Concepto", 34), Columna("Valor", 18)],
            [
                ["Periodo", periodo],
                ["Ventas confirmadas o enviadas", len(registradas)],
                ["Pedidos pendientes", pendientes],
                ["Pedidos cancelados", len(ventas) - len(registradas) - pendientes],
                ["Ventas sin cliente", sum(1 for v in registradas if v.cliente is None)],
                ["Ingresos", ingresos_productos],
                ["Ganancia estimada", ganancia],
            ],
            primera=True,
        )
        for fila in (7, 8):
            resumen.cell(row=fila, column=2).number_format = FORMATO_MONEDA
        for columna in (1, 2):
            resumen.cell(row=7, column=columna).font = Font(bold=True)
        resumen.auto_filter.ref = None
        resumen.append([])
        resumen.append(["Solo suman los pedidos confirmados o enviados."])

        agregar_hoja(
            libro,
            "Ventas",
            COLUMNAS_VENTAS,
            (
                [
                    venta.id,
                    venta.codigo_pedido or "",
                    fecha_local(venta.creado_en),
                    venta.cliente.nombre if venta.cliente else "Sin cliente",
                    (venta.cliente.telefono if venta.cliente else None) or "",
                    sum(detalle.cantidad for detalle in venta.detalles),
                    float(venta.total),
                    ETIQUETAS_ESTADO.get(venta.estado, venta.estado),
                    ETIQUETAS_PAGO.get(venta.metodo_pago, ""),
                    venta.motivo_anulacion or "",
                    venta.notas or "",
                ]
                for venta in ventas
            ),
        )
        agregar_hoja(
            libro,
            "Productos vendidos",
            COLUMNAS_PRODUCTOS_VENDIDOS,
            (
                [
                    venta.id,
                    fecha_local(venta.creado_en),
                    ETIQUETAS_ESTADO.get(venta.estado, venta.estado),
                    detalle.nombre_producto,
                    detalle.cantidad,
                    float(detalle.precio_unitario),
                    float(detalle.subtotal),
                    float(detalle.costo_unitario),
                    float(detalle.subtotal)
                    - float(detalle.costo_unitario) * detalle.cantidad,
                    detalle.sku or "",
                ]
                for venta in ventas
                for detalle in venta.detalles
            ),
        )
        return libro_a_bytes(libro)

    def preparar_venta(
        self,
        detalles,
        *,
        cliente: Cliente | None = None,
        crear_cliente: bool = True,
        nombre_cliente: str | None = None,
        telefono_cliente: str | None = None,
        ciudad_cliente: str | None = None,
        direccion_cliente: str | None = None,
        codigo_pedido: str | None = None,
        notas: str | None = None,
        metodo_pago: str | None = None,
        estado: str = EstadoVenta.CONFIRMADO.value,
        exigir_habilitados: bool = True,
    ) -> Venta:
        """Prepara un pedido sin confirmar la transacción.

        Los precios y el total se calculan en el servidor. Si el estado es
        «confirmado», bloquea el inventario, valida existencias y lo descuenta;
        «pendiente» solo guarda el pedido.
        """
        productos_ids = [detalle.producto_id for detalle in detalles]
        productos = {
            producto.id: producto
            for producto in self.bd.scalars(
                select(Producto)
                .where(Producto.id.in_(productos_ids))
                .with_for_update(of=Producto)
            ).all()
        }
        if len(productos) != len(productos_ids):
            raise ErrorNoEncontrado("Uno o más productos de la venta no existen.")

        if exigir_habilitados:
            for detalle in detalles:
                producto = productos[detalle.producto_id]
                if not producto.habilitado:
                    raise ErrorConflicto(
                        f"El producto '{producto.nombre}' está deshabilitado "
                        "para comercialización."
                    )

        total = Decimal("0")
        preparados: list[tuple[Producto, int, Decimal, Decimal, Decimal]] = []
        for detalle in detalles:
            producto = productos[detalle.producto_id]
            precio_unitario = a_dinero(producto.precio)
            costo_unitario = a_dinero(producto.costo)
            subtotal = a_dinero(precio_unitario * detalle.cantidad)
            total += subtotal
            preparados.append(
                (producto, detalle.cantidad, precio_unitario, costo_unitario, subtotal)
            )

        if cliente is None and crear_cliente:
            cliente = obtener_o_crear_cliente(
                self.bd,
                nombre_cliente or "Cliente sin nombre",
                telefono_cliente,
                ciudad=ciudad_cliente,
                direccion=direccion_cliente,
            )

        venta = Venta(
            cliente=cliente,
            codigo_pedido=codigo_pedido,
            total=a_dinero(total),
            notas=notas.strip() if notas else None,
            metodo_pago=metodo_pago,
            estado=EstadoVenta.PENDIENTE.value,
        )
        self.bd.add(venta)
        self.bd.flush()

        for producto, cantidad, precio_unitario, costo_unitario, subtotal in preparados:
            venta.detalles.append(
                DetalleVenta(
                    venta_id=venta.id,
                    producto_id=producto.id,
                    nombre_producto=producto.nombre,
                    cantidad=cantidad,
                    precio_unitario=precio_unitario,
                    costo_unitario=costo_unitario,
                    subtotal=subtotal,
                )
            )
        self.bd.flush()

        if estado == EstadoVenta.CONFIRMADO.value:
            self._descontar_inventario(venta)
            venta.estado = EstadoVenta.CONFIRMADO.value
            venta.confirmada_en = _ahora()
        return venta

    def _descontar_inventario(self, venta: Venta) -> None:
        """Bloquea el inventario de cada línea, valida y descuenta (sin commit)."""
        productos_ids = sorted({detalle.producto_id for detalle in venta.detalles})
        inventarios = {
            inventario.producto_id: inventario
            for inventario in self.inventario.obtener_para_actualizar_por_productos(
                productos_ids
            )
        }
        for detalle in venta.detalles:
            inventario = inventarios.get(detalle.producto_id)
            if inventario is None:
                raise ErrorConflicto(
                    f"El producto '{detalle.nombre_producto}' no tiene inventario "
                    "inicializado."
                )
            if inventario.cantidad < detalle.cantidad:
                raise ErrorConflicto(
                    f"Existencias insuficientes para '{detalle.nombre_producto}'. "
                    f"Disponible: {inventario.cantidad}."
                )
        for detalle in venta.detalles:
            inventario = inventarios[detalle.producto_id]
            inventario.cantidad -= detalle.cantidad
            self.bd.add(
                MovimientoInventario(
                    producto_id=detalle.producto_id,
                    tipo_movimiento=TipoMovimiento.SALIDA.value,
                    cantidad=detalle.cantidad,
                    existencia_resultante=inventario.cantidad,
                    motivo=f"Venta #{venta.id}",
                    venta_id=venta.id,
                )
            )

    def _devolver_inventario(self, venta: Venta) -> None:
        """Devuelve al inventario lo que el pedido había descontado (sin commit)."""
        productos_ids = sorted({detalle.producto_id for detalle in venta.detalles})
        inventarios = {
            inventario.producto_id: inventario
            for inventario in self.inventario.obtener_para_actualizar_por_productos(
                productos_ids
            )
        }
        motivo = f"Cancelación de venta #{venta.id}"
        for detalle in venta.detalles:
            inventario = inventarios.get(detalle.producto_id)
            if inventario is None:
                raise ErrorConflicto(
                    f"El producto '{detalle.nombre_producto}' no tiene "
                    "inventario inicializado."
                )
            inventario.cantidad += detalle.cantidad
            self.bd.add(
                MovimientoInventario(
                    producto_id=detalle.producto_id,
                    tipo_movimiento=TipoMovimiento.ENTRADA.value,
                    cantidad=detalle.cantidad,
                    existencia_resultante=inventario.cantidad,
                    motivo=motivo,
                    venta_id=venta.id,
                )
            )

    def _mensaje_codigo_existente(self, codigo: str, existente: Venta) -> str:
        if existente.estado == EstadoVenta.PENDIENTE.value:
            return (
                f"El pedido {codigo} ya llegó desde la tienda (#{existente.id}, pendiente). "
                "Confírmalo desde Ventas para descontar el inventario."
            )
        return f"El pedido {codigo} ya está registrado en la venta #{existente.id}."

    def registrar(self, datos: VentaCrear) -> VentaSalida:
        """Registra una venta (o un pedido pendiente) en una sola transacción.

        El total se calcula siempre en el servidor a partir del precio vigente
        del producto. Se guarda una instantánea del precio y del costo para que
        los reportes históricos no cambien si el producto se actualiza después.
        """
        if datos.codigo_pedido:
            existente = self.ventas.obtener_por_codigo(datos.codigo_pedido)
            if existente is not None:
                raise ErrorConflicto(self._mensaje_codigo_existente(datos.codigo_pedido, existente))
        cliente = None
        if datos.cliente_id is not None:
            cliente = self.bd.get(Cliente, datos.cliente_id)
            if cliente is None:
                raise ErrorNoEncontrado("El cliente seleccionado no existe.")
        try:
            venta = self.preparar_venta(
                datos.detalles,
                cliente=cliente,
                crear_cliente=cliente is None and bool(datos.nombre_cliente or datos.telefono_cliente),
                nombre_cliente=datos.nombre_cliente,
                telefono_cliente=datos.telefono_cliente,
                ciudad_cliente=datos.ciudad_cliente,
                direccion_cliente=datos.direccion_cliente,
                codigo_pedido=datos.codigo_pedido,
                notas=datos.notas,
                metodo_pago=datos.metodo_pago,
                estado=datos.estado,
            )
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("Este pedido ya fue registrado.") from exc
        except Exception:
            self.bd.rollback()
            raise

        return self.obtener(venta.id)

    def cambiar_estado(self, venta_id: int, datos: VentaCambiarEstado) -> VentaSalida:
        """Avanza o cancela un pedido; el inventario se mueve en la misma transacción."""
        try:
            venta = self.ventas.obtener_para_actualizar(venta_id)
            if venta is None:
                raise ErrorNoEncontrado("Venta no encontrada.")
            actual, nuevo = venta.estado, datos.estado
            if actual == nuevo:
                raise ErrorConflicto(
                    f"El pedido ya está {ETIQUETAS_ESTADO[nuevo].lower()}."
                )
            if nuevo not in TRANSICIONES.get(actual, set()):
                if actual == EstadoVenta.CANCELADO.value:
                    raise ErrorConflicto("El pedido está cancelado: ya no cambia de estado.")
                raise ErrorConflicto(
                    f"Un pedido {ETIQUETAS_ESTADO[actual].lower()} no puede pasar a "
                    f"{ETIQUETAS_ESTADO[nuevo].lower()}."
                )

            if nuevo == EstadoVenta.CONFIRMADO.value and actual == EstadoVenta.PENDIENTE.value:
                self._asignar_cliente_al_confirmar(venta, datos)
                if datos.metodo_pago:
                    venta.metodo_pago = datos.metodo_pago
                self._descontar_inventario(venta)
                venta.confirmada_en = _ahora()
            elif nuevo == EstadoVenta.CONFIRMADO.value:
                venta.enviada_en = None
            elif nuevo == EstadoVenta.ENVIADO.value:
                venta.enviada_en = _ahora()
            else:
                if actual in ESTADOS_CON_STOCK:
                    if not datos.motivo or len(datos.motivo) < 3:
                        raise ErrorValidacion(
                            "Escribe el motivo de la cancelación (mínimo 3 caracteres): "
                            "el inventario de este pedido se devolverá."
                        )
                    self._devolver_inventario(venta)
                venta.anulada_en = _ahora()
                venta.motivo_anulacion = datos.motivo
            venta.estado = nuevo
            self.bd.commit()
        except Exception:
            self.bd.rollback()
            raise
        return self.obtener(venta_id)

    def _asignar_cliente_al_confirmar(self, venta: Venta, datos: VentaCambiarEstado) -> None:
        if datos.cliente_id is not None:
            cliente = self.bd.get(Cliente, datos.cliente_id)
            if cliente is None:
                raise ErrorNoEncontrado("El cliente seleccionado no existe.")
            venta.cliente = cliente
        elif venta.cliente is None and (datos.nombre_cliente or datos.telefono_cliente):
            if datos.telefono_cliente and not datos.nombre_cliente:
                raise ErrorValidacion("Indica el nombre del cliente junto con su teléfono.")
            venta.cliente = obtener_o_crear_cliente(
                self.bd, datos.nombre_cliente, datos.telefono_cliente
            )

    def anular(self, venta_id: int, datos: VentaAnular) -> VentaSalida:
        """Cancela una venta y devuelve el stock (ruta conservada por compatibilidad)."""
        return self.cambiar_estado(
            venta_id, VentaCambiarEstado(estado=EstadoVenta.CANCELADO.value, motivo=datos.motivo)
        )

    def crear_pedido_tienda(self, datos: PedidoTiendaCrear) -> tuple[PedidoTiendaRespuesta, bool]:
        """Guarda como «pendiente» el pedido que la tienda manda por WhatsApp.

        No descuenta inventario ni crea clientes (el mensaje aún no está
        confirmado). Si el código ya existe responde lo que hay, sin duplicar.
        Devuelve la respuesta y si el pedido se creó en esta llamada.
        """
        existente = self.ventas.obtener_por_codigo(datos.codigo)
        if existente is not None:
            return (
                PedidoTiendaRespuesta(
                    codigo=datos.codigo, estado=existente.estado, total=float(existente.total)
                ),
                False,
            )

        skus = [item.sku for item in datos.items]
        variantes = {
            producto.sku.upper(): producto
            for producto in self.bd.scalars(
                select(Producto).where(func.upper(Producto.sku).in_(skus))
            ).all()
        }
        desconocidos = [sku for sku in skus if sku not in variantes]
        if desconocidos:
            raise ErrorValidacion(f"SKU desconocido: {', '.join(desconocidos)}.")

        partes = [NOTA_PEDIDO_TIENDA]
        for etiqueta, valor in (
            ("Nombre", datos.nombre),
            ("Ciudad", datos.ciudad),
            ("Dirección", datos.direccion),
            ("Observaciones", datos.observaciones),
        ):
            if valor:
                partes.append(f"{etiqueta}: {valor}")
        detalles = [
            DetalleVentaCrear(producto_id=variantes[item.sku].id, cantidad=item.cantidad)
            for item in datos.items
        ]
        try:
            venta = self.preparar_venta(
                detalles,
                crear_cliente=False,
                codigo_pedido=datos.codigo,
                notas="\n".join(partes),
                estado=EstadoVenta.PENDIENTE.value,
                exigir_habilitados=False,
            )
            self.bd.commit()
        except IntegrityError:
            # Dos envíos simultáneos del mismo código: gana el primero.
            self.bd.rollback()
            existente = self.ventas.obtener_por_codigo(datos.codigo)
            if existente is None:
                raise
            return (
                PedidoTiendaRespuesta(
                    codigo=datos.codigo, estado=existente.estado, total=float(existente.total)
                ),
                False,
            )
        except Exception:
            self.bd.rollback()
            raise
        return (
            PedidoTiendaRespuesta(codigo=datos.codigo, estado=venta.estado, total=float(venta.total)),
            True,
        )

    def asignar_cliente(self, venta_id: int, datos: VentaAsignarCliente) -> VentaSalida:
        venta = self.ventas.obtener(venta_id)
        if venta is None:
            raise ErrorNoEncontrado("Venta no encontrada.")
        if datos.cliente_id is None:
            venta.cliente = None
        else:
            cliente = self.bd.get(Cliente, datos.cliente_id)
            if cliente is None:
                raise ErrorNoEncontrado("El cliente seleccionado no existe.")
            venta.cliente = cliente
        self.bd.commit()
        return self.obtener(venta_id)

    def interpretar_pedido(self, datos: InterpretarPedido) -> PedidoInterpretado:
        """Lee el mensaje de WhatsApp y propone la venta, sin guardar nada."""
        pedido = leer_pedido(datos.mensaje)
        advertencias: list[str] = []
        if not pedido.items:
            advertencias.append(
                "No encontré productos en el mensaje. Revisa que hayas copiado el pedido completo."
            )

        venta_existente_id = None
        venta_existente_estado = None
        if pedido.codigo:
            existente = self.ventas.obtener_por_codigo(pedido.codigo)
            if existente is not None:
                # El panel arma el aviso (pendiente o ya registrado) con estos datos.
                venta_existente_id = existente.id
                venta_existente_estado = existente.estado

        productos = list(
            self.bd.scalars(select(Producto).options(selectinload(Producto.inventario))).unique().all()
        )
        por_sku = {p.sku.upper(): p for p in productos}
        por_slug = {p.slug: p for p in productos}
        por_nombre = {p.nombre.strip().lower(): p for p in productos}

        lineas: list[LineaPedidoInterpretada] = []
        for item in pedido.items:
            referencia = (item.referencia or "").strip()
            producto = (
                (por_sku.get(referencia.upper()) or por_slug.get(referencia.lower()))
                if referencia
                else None
            ) or por_nombre.get(item.nombre.strip().lower())
            advertencia = None
            if producto is None:
                advertencia = "No encontré este producto. Elígelo manualmente."
            elif not producto.habilitado:
                advertencia = "El producto está oculto en la tienda."
            elif producto.existencia < item.cantidad:
                advertencia = f"Solo hay {producto.existencia} en inventario."
            elif item.precio_unitario and int(producto.precio) != item.precio_unitario:
                advertencia = "El precio cambió desde que el cliente armó el pedido."
            lineas.append(
                LineaPedidoInterpretada(
                    cantidad=item.cantidad,
                    nombre_mensaje=item.nombre,
                    referencia=item.referencia,
                    sku=producto.sku if producto else None,
                    precio_mensaje=item.precio_unitario,
                    producto_id=producto.id if producto else None,
                    nombre_producto=producto.nombre if producto else None,
                    precio_actual=float(producto.precio) if producto else None,
                    existencia=producto.existencia if producto else None,
                    advertencia=advertencia,
                )
            )

        telefono = normalizar_telefono(datos.telefono or pedido.telefono)
        cliente_existente = None
        if telefono:
            cliente = self.bd.scalar(select(Cliente).where(Cliente.telefono == telefono))
            if cliente is not None:
                cliente_existente = ClienteSalida.model_validate(cliente)

        return PedidoInterpretado(
            codigo_pedido=pedido.codigo,
            venta_existente_id=venta_existente_id,
            venta_existente_estado=venta_existente_estado,
            nombre=pedido.nombre,
            telefono=telefono,
            ciudad=pedido.ciudad,
            direccion=pedido.direccion,
            observaciones=pedido.observaciones,
            total_estimado=pedido.total_estimado,
            cliente_existente=cliente_existente,
            lineas=lineas,
            advertencias=advertencias,
        )
