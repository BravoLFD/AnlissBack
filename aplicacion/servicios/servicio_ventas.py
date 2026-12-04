from datetime import datetime, timezone
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.venta import (
    ClienteSalida,
    InterpretarPedido,
    LineaPedidoInterpretada,
    PedidoInterpretado,
    VentaAnular,
    VentaAsignarCliente,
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
from aplicacion.modelos.enumeraciones import EstadoVenta, TipoMovimiento
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado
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
    Columna("Motivo de anulación", 30),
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
]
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
            return venta.estado != EstadoVenta.ANULADA.value

        registradas = [venta for venta in ventas if es_registrada(venta)]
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
                ["Ventas registradas", len(registradas)],
                ["Ventas anuladas", len(ventas) - len(registradas)],
                ["Ventas sin cliente", sum(1 for v in registradas if v.cliente is None)],
                ["Ingresos", ingresos_productos],
                ["Ganancia estimada", ganancia],
            ],
            primera=True,
        )
        for fila in (6, 7):
            resumen.cell(row=fila, column=2).number_format = FORMATO_MONEDA
        for columna in (1, 2):
            resumen.cell(row=6, column=columna).font = Font(bold=True)
        resumen.auto_filter.ref = None
        resumen.append([])
        resumen.append(["Las ventas anuladas no suman en los ingresos."])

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
                    "Registrada" if es_registrada(venta) else "Anulada",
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
                    "Registrada" if es_registrada(venta) else "Anulada",
                    detalle.nombre_producto,
                    detalle.cantidad,
                    float(detalle.precio_unitario),
                    float(detalle.subtotal),
                    float(detalle.costo_unitario),
                    float(detalle.subtotal)
                    - float(detalle.costo_unitario) * detalle.cantidad,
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
    ) -> Venta:
        """Prepara una venta y descuenta inventario sin confirmar la transacción.

        Bloquea productos e inventario, valida existencias y calcula totales en
        el servidor.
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

        for detalle in detalles:
            producto = productos[detalle.producto_id]
            if not producto.habilitado:
                raise ErrorConflicto(
                    f"El producto '{producto.nombre}' está deshabilitado "
                    "para comercialización."
                )

        inventarios = {
            inventario.producto_id: inventario
            for inventario in self.inventario.obtener_para_actualizar_por_productos(
                productos_ids
            )
        }

        total = Decimal("0")
        preparados: list[tuple[Producto, int, Decimal, Decimal, Decimal]] = []
        for detalle in detalles:
            producto = productos[detalle.producto_id]
            inventario = inventarios.get(producto.id)
            if inventario is None:
                raise ErrorConflicto(
                    f"El producto '{producto.nombre}' no tiene inventario "
                    "inicializado."
                )
            if inventario.cantidad < detalle.cantidad:
                raise ErrorConflicto(
                    f"Existencias insuficientes para '{producto.nombre}'. "
                    f"Disponible: {inventario.cantidad}."
                )
            precio_unitario = a_dinero(producto.precio)
            costo_unitario = a_dinero(producto.costo)
            subtotal = a_dinero(precio_unitario * detalle.cantidad)
            total += subtotal
            preparados.append(
                (
                    producto,
                    detalle.cantidad,
                    precio_unitario,
                    costo_unitario,
                    subtotal,
                )
            )

        if cliente is None and crear_cliente:
            cliente = obtener_o_crear_cliente(
                self.bd,
                nombre_cliente or "Clienta sin nombre",
                telefono_cliente,
                ciudad=ciudad_cliente,
                direccion=direccion_cliente,
            )

        venta = Venta(
            cliente=cliente,
            codigo_pedido=codigo_pedido,
            total=a_dinero(total),
            notas=notas.strip() if notas else None,
        )
        self.bd.add(venta)
        self.bd.flush()

        for (
            producto,
            cantidad,
            precio_unitario,
            costo_unitario,
            subtotal,
        ) in preparados:
            self.bd.add(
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
            inventario = inventarios[producto.id]
            inventario.cantidad -= cantidad
            self.bd.add(
                MovimientoInventario(
                    producto_id=producto.id,
                    tipo_movimiento=TipoMovimiento.SALIDA.value,
                    cantidad=cantidad,
                    existencia_resultante=inventario.cantidad,
                    motivo=f"Venta #{venta.id}",
                    venta_id=venta.id,
                )
            )

        return venta

    def registrar(self, datos: VentaCrear) -> VentaSalida:
        """Registra una venta y descuenta inventario en una sola transacción.

        El total se calcula siempre en el servidor a partir del precio vigente
        del producto. Se guarda una instantánea del precio y del costo para que
        los reportes históricos no cambien si el producto se actualiza después.
        """
        if datos.codigo_pedido:
            existente = self.ventas.obtener_por_codigo(datos.codigo_pedido)
            if existente is not None:
                raise ErrorConflicto(
                    f"El pedido {datos.codigo_pedido} ya está registrado en la venta #{existente.id}."
                )
        cliente = None
        if datos.cliente_id is not None:
            cliente = self.bd.get(Cliente, datos.cliente_id)
            if cliente is None:
                raise ErrorNoEncontrado("La clienta seleccionada no existe.")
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
            )
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("Este pedido ya fue registrado.") from exc
        except Exception:
            self.bd.rollback()
            raise

        return self.obtener(venta.id)

    def anular(self, venta_id: int, datos: VentaAnular) -> VentaSalida:
        """Anula una venta, devuelve el stock y deja constancia del motivo.

        La venta se conserva marcada como anulada: no se eliminan sus detalles
        ni sus movimientos originales. Cada producto devuelto genera una
        entrada de inventario y todo ocurre en una sola transacción.
        """
        try:
            venta = self.ventas.obtener_para_actualizar(venta_id)
            if venta is None:
                raise ErrorNoEncontrado("Venta no encontrada.")
            if venta.estado == EstadoVenta.ANULADA.value:
                raise ErrorConflicto("La venta ya está anulada.")

            productos_ids = [detalle.producto_id for detalle in venta.detalles]
            inventarios = {
                inventario.producto_id: inventario
                for inventario in self.inventario.obtener_para_actualizar_por_productos(
                    productos_ids
                )
            }

            motivo = f"Anulación de venta #{venta.id}"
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

            venta.estado = EstadoVenta.ANULADA.value
            venta.anulada_en = datetime.now(timezone.utc)
            venta.motivo_anulacion = datos.motivo
            self.bd.commit()
        except Exception:
            self.bd.rollback()
            raise

        return self.obtener(venta_id)

    def asignar_cliente(self, venta_id: int, datos: VentaAsignarCliente) -> VentaSalida:
        venta = self.ventas.obtener(venta_id)
        if venta is None:
            raise ErrorNoEncontrado("Venta no encontrada.")
        if datos.cliente_id is None:
            venta.cliente = None
        else:
            cliente = self.bd.get(Cliente, datos.cliente_id)
            if cliente is None:
                raise ErrorNoEncontrado("La clienta seleccionada no existe.")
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
        if pedido.codigo:
            existente = self.ventas.obtener_por_codigo(pedido.codigo)
            if existente is not None:
                venta_existente_id = existente.id
                advertencias.append(
                    f"Este pedido ya está registrado en la venta #{existente.id}."
                )

        productos = list(
            self.bd.scalars(select(Producto).options(selectinload(Producto.inventario))).unique().all()
        )
        por_slug = {p.slug: p for p in productos}
        por_nombre = {p.nombre.strip().lower(): p for p in productos}

        lineas: list[LineaPedidoInterpretada] = []
        for item in pedido.items:
            producto = (por_slug.get(item.referencia) if item.referencia else None) or por_nombre.get(
                item.nombre.strip().lower()
            )
            advertencia = None
            if producto is None:
                advertencia = "No encontré este producto. Elígelo manualmente."
            elif not producto.habilitado:
                advertencia = "El producto está oculto en la tienda."
            elif producto.existencia < item.cantidad:
                advertencia = f"Solo hay {producto.existencia} en inventario."
            elif item.precio_unitario and int(producto.precio) != item.precio_unitario:
                advertencia = "El precio cambió desde que la clienta armó el pedido."
            lineas.append(
                LineaPedidoInterpretada(
                    cantidad=item.cantidad,
                    nombre_mensaje=item.nombre,
                    referencia=item.referencia,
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
