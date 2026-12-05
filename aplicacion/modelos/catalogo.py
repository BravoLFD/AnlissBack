from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from aplicacion.modelos.enumeraciones import EstadoVenta
from aplicacion.nucleo.base_datos import Base

if TYPE_CHECKING:
    from aplicacion.modelos.multimedia import ImagenProducto


class Categoria(Base):
    __tablename__ = "categorias"
    __table_args__ = (
        UniqueConstraint("nombre", name="uq_categorias_nombre"),
        UniqueConstraint("identificador_url", name="uq_categorias_identificador"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80), nullable=False)
    identificador_url: Mapped[str] = mapped_column(String(100), nullable=False)
    orden: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    productos: Mapped[list["Producto"]] = relationship(back_populates="categoria")
    modelos: Mapped[list["ModeloProducto"]] = relationship(back_populates="categoria")


def etiqueta_variante(color: str | None, material: str | None, estilo: str | None) -> str:
    """«Gris · Lona · Peludo»: los atributos que tenga la variante, en orden."""
    return " · ".join(valor for valor in (color, material, estilo) if valor)


class ModeloProducto(Base):
    """Producto tal como lo ve el cliente (p. ej. «Neceser gigante»).

    Agrupa sus variantes: cada fila de ``productos`` es una variante con SKU,
    color, material, estilo, precio e inventario propios. Las fotos cuelgan
    del modelo y, opcionalmente, de un color (``ImagenProducto.color``).
    """

    __tablename__ = "modelos_producto"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_modelos_producto_slug"),
        Index("ix_modelos_producto_categoria_id", "categoria_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160), nullable=False)
    # Identificador estable en la tienda (URL ?pieza=…).
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    resumen: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    descripcion: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Una característica por línea.
    caracteristicas: Mapped[str] = mapped_column(Text, nullable=False, default="")
    insignia: Mapped[str | None] = mapped_column(String(40), nullable=True)
    orden: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    categoria_id: Mapped[int] = mapped_column(
        ForeignKey("categorias.id", ondelete="RESTRICT"), nullable=False
    )
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    categoria: Mapped[Categoria] = relationship(back_populates="modelos", lazy="joined")
    variantes: Mapped[list["Producto"]] = relationship(
        back_populates="modelo", order_by="(Producto.orden, Producto.id)"
    )
    imagenes: Mapped[list["ImagenProducto"]] = relationship(
        back_populates="modelo",
        cascade="all, delete-orphan",
        order_by="ImagenProducto.posicion",
        passive_deletes=True,
    )

    @property
    def lista_caracteristicas(self) -> list[str]:
        return [linea.strip() for linea in (self.caracteristicas or "").splitlines() if linea.strip()]

    def imagenes_de_color(self, color: str | None) -> list["ImagenProducto"]:
        """Fotos del color pedido; si no hay, las generales (color vacío)."""
        ordenadas = sorted(self.imagenes, key=lambda i: (not i.es_principal, i.posicion, i.id))
        if color:
            propias = [i for i in ordenadas if (i.color or "").lower() == color.lower()]
            if propias:
                return propias
        generales = [i for i in ordenadas if not i.color]
        return generales

    @property
    def url_imagen_principal(self) -> str | None:
        fotos = self.imagenes_de_color(None) or sorted(
            self.imagenes, key=lambda i: (not i.es_principal, i.posicion, i.id)
        )
        return fotos[0].url if fotos else None

    @property
    def nombre_categoria(self) -> str:
        return self.categoria.nombre if self.categoria else ""

    @property
    def variantes_activas(self) -> list["Producto"]:
        return [v for v in self.variantes if v.habilitado]

    @property
    def precio_desde(self) -> float:
        """Precio más bajo entre las variantes a la venta («Desde $X»)."""
        precios = [float(v.precio) for v in (self.variantes_activas or self.variantes)]
        return min(precios) if precios else 0.0

    @property
    def precio_hasta(self) -> float:
        precios = [float(v.precio) for v in (self.variantes_activas or self.variantes)]
        return max(precios) if precios else 0.0

    @property
    def existencia_total(self) -> int:
        return sum(v.existencia for v in self.variantes_activas)

    @property
    def variantes_disponibles(self) -> int:
        return sum(1 for v in self.variantes_activas if v.existencia > 0)

    @property
    def disponible(self) -> bool:
        return bool(self.activo) and self.variantes_disponibles > 0


class Producto(Base):
    """Variante vendible de un modelo: un SKU con su precio e inventario.

    Ventas, inventario y estadísticas trabajan a este nivel. ``nombre`` se
    guarda completo («Neceser · Gris · Lona · Peludo») para reportes y
    recibos; ``categoria_id`` repite la del modelo para filtrar sin uniones.
    """

    __tablename__ = "productos"
    __table_args__ = (
        CheckConstraint("costo >= 0", name="ck_productos_costo_no_negativo"),
        CheckConstraint("precio >= 0", name="ck_productos_precio_no_negativo"),
        Index("ix_productos_habilitado_nombre", "habilitado", "nombre"),
        Index("ix_productos_categoria_id", "categoria_id"),
        Index("ix_productos_modelo_id", "modelo_id"),
        UniqueConstraint("slug", name="uq_productos_slug"),
        UniqueConstraint("sku", name="uq_productos_sku"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    modelo_id: Mapped[int] = mapped_column(
        ForeignKey("modelos_producto.id", ondelete="RESTRICT"), nullable=False
    )
    sku: Mapped[str] = mapped_column(String(40), nullable=False)
    color: Mapped[str | None] = mapped_column(String(60), nullable=True)
    material: Mapped[str | None] = mapped_column(String(60), nullable=True)
    estilo: Mapped[str | None] = mapped_column(String(60), nullable=True)
    nombre: Mapped[str] = mapped_column(String(160), nullable=False)
    # Identificador estable en la tienda (lo usan los carritos guardados).
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    orden: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    costo: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    precio: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    categoria_id: Mapped[int] = mapped_column(
        ForeignKey("categorias.id", ondelete="RESTRICT"), nullable=False
    )
    habilitado: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    modelo: Mapped[ModeloProducto] = relationship(back_populates="variantes", lazy="joined")
    categoria: Mapped[Categoria] = relationship(back_populates="productos", lazy="joined")
    inventario: Mapped["Inventario | None"] = relationship(
        back_populates="producto", uselist=False, cascade="all, delete-orphan"
    )

    # Datos de presentación: viven en el modelo y se leen desde aquí para que
    # las pantallas y reportes de una variante sigan funcionando igual.
    @property
    def nombre_modelo(self) -> str:
        return self.modelo.nombre if self.modelo else self.nombre

    @property
    def etiqueta_variante(self) -> str:
        return etiqueta_variante(self.color, self.material, self.estilo)

    @property
    def resumen(self) -> str:
        return self.modelo.resumen if self.modelo else ""

    @property
    def descripcion(self) -> str:
        return self.modelo.descripcion if self.modelo else ""

    @property
    def insignia(self) -> str | None:
        return self.modelo.insignia if self.modelo else None

    @property
    def lista_caracteristicas(self) -> list[str]:
        return self.modelo.lista_caracteristicas if self.modelo else []

    @property
    def imagenes(self) -> list["ImagenProducto"]:
        return self.modelo.imagenes_de_color(self.color) if self.modelo else []

    @property
    def existencia(self) -> int:
        return self.inventario.cantidad if self.inventario else 0

    @property
    def existencia_minima(self) -> int:
        return self.inventario.cantidad_minima if self.inventario else 0

    @property
    def inventario_bajo(self) -> bool:
        return self.existencia <= self.existencia_minima

    @property
    def disponible(self) -> bool:
        activo = self.modelo.activo if self.modelo else True
        return bool(self.habilitado) and activo and self.existencia > 0

    @property
    def utilidad_estimada(self) -> float:
        return float((self.precio or Decimal("0")) - (self.costo or Decimal("0")))

    @property
    def margen_utilidad(self) -> float:
        precio = float(self.precio or 0)
        if precio <= 0:
            return 0.0
        return round(self.utilidad_estimada / precio * 100, 2)

    @property
    def url_imagen_principal(self) -> str | None:
        fotos = self.imagenes
        if fotos:
            return fotos[0].url
        return self.modelo.url_imagen_principal if self.modelo else None


class Inventario(Base):
    __tablename__ = "inventario"
    __table_args__ = (
        CheckConstraint("cantidad >= 0", name="ck_inventario_cantidad_no_negativa"),
        CheckConstraint(
            "cantidad_minima >= 0", name="ck_inventario_minimo_no_negativo"
        ),
        Index("ix_inventario_bajo", "cantidad", "cantidad_minima"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    cantidad: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cantidad_minima: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    producto: Mapped[Producto] = relationship(back_populates="inventario", lazy="joined")

    @property
    def nombre_producto(self) -> str:
        return self.producto.nombre if self.producto else ""

    @property
    def sku(self) -> str | None:
        return self.producto.sku if self.producto else None

    @property
    def inventario_bajo(self) -> bool:
        return self.cantidad <= self.cantidad_minima


class Cliente(Base):
    """Cliente de Anliss. El teléfono (normalizado) es la clave natural."""

    __tablename__ = "clientes"
    __table_args__ = (
        UniqueConstraint("telefono", name="uq_clientes_telefono"),
        Index("ix_clientes_nombre", "nombre"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160), nullable=False)
    telefono: Mapped[str | None] = mapped_column(String(30), nullable=True)
    ciudad: Mapped[str | None] = mapped_column(String(80), nullable=True)
    direccion: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notas: Mapped[str | None] = mapped_column(Text, nullable=True)
    cumpleanos: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Ley 1581: autorización expresa para escribirle con novedades.
    autoriza_marketing: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    ventas: Mapped[list["Venta"]] = relationship(back_populates="cliente")


class Venta(Base):
    __tablename__ = "ventas"
    __table_args__ = (
        CheckConstraint("total >= 0", name="ck_ventas_total_no_negativo"),
        CheckConstraint(
            "estado IN ('pendiente', 'confirmado', 'enviado', 'cancelado')",
            name="ck_ventas_estado",
        ),
        Index("ix_ventas_creado_en", "creado_en"),
        Index("ix_ventas_cliente_id", "cliente_id"),
        UniqueConstraint("codigo_pedido", name="uq_ventas_codigo_pedido"),
        Index("ix_ventas_estado", "estado"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_id: Mapped[int | None] = mapped_column(
        ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=True
    )
    # Código ANL-XXXX del mensaje de WhatsApp; evita registrar dos veces un pedido.
    codigo_pedido: Mapped[str | None] = mapped_column(String(20), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    notas: Mapped[str | None] = mapped_column(Text, nullable=True)
    # «efectivo» o «transferencia»; las ventas anteriores quedan sin dato.
    metodo_pago: Mapped[str | None] = mapped_column(String(20), nullable=True)
    estado: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=EstadoVenta.CONFIRMADO.value,
        server_default=EstadoVenta.CONFIRMADO.value,
    )
    confirmada_en: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    enviada_en: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Fecha de cancelación (el nombre se conserva de cuando se llamaba «anular»).
    anulada_en: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    motivo_anulacion: Mapped[str | None] = mapped_column(String(255), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    cliente: Mapped[Cliente | None] = relationship(
        back_populates="ventas", lazy="joined"
    )
    detalles: Mapped[list["DetalleVenta"]] = relationship(
        back_populates="venta", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def total_unidades(self) -> int:
        return sum(detalle.cantidad for detalle in self.detalles)


class DetalleVenta(Base):
    __tablename__ = "detalles_venta"
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_detalles_venta_cantidad_positiva"),
        CheckConstraint(
            "precio_unitario >= 0", name="ck_detalles_venta_precio_no_negativo"
        ),
        CheckConstraint(
            "costo_unitario >= 0", name="ck_detalles_venta_costo_no_negativo"
        ),
        CheckConstraint("subtotal >= 0", name="ck_detalles_venta_subtotal_no_negativo"),
        UniqueConstraint("venta_id", "producto_id", name="uq_detalles_venta_producto"),
        Index("ix_detalles_venta_producto_id", "producto_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    venta_id: Mapped[int] = mapped_column(
        ForeignKey("ventas.id", ondelete="CASCADE"), nullable=False
    )
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False
    )
    nombre_producto: Mapped[str] = mapped_column(String(160), nullable=False)
    cantidad: Mapped[int] = mapped_column(Integer, nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    venta: Mapped[Venta] = relationship(back_populates="detalles")
    producto: Mapped[Producto] = relationship(lazy="joined")

    @property
    def sku(self) -> str | None:
        return self.producto.sku if self.producto else None


class MovimientoInventario(Base):
    __tablename__ = "movimientos_inventario"
    __table_args__ = (
        CheckConstraint(
            "cantidad > 0", name="ck_movimientos_inventario_cantidad_positiva"
        ),
        CheckConstraint(
            "tipo_movimiento IN ('entrada', 'salida')",
            name="ck_movimientos_inventario_tipo",
        ),
        Index(
            "ix_movimientos_inventario_producto_creado",
            "producto_id",
            "creado_en",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False
    )
    tipo_movimiento: Mapped[str] = mapped_column(String(20), nullable=False)
    cantidad: Mapped[int] = mapped_column(Integer, nullable=False)
    existencia_resultante: Mapped[int] = mapped_column(Integer, nullable=False)
    motivo: Mapped[str | None] = mapped_column(String(255), nullable=True)
    venta_id: Mapped[int | None] = mapped_column(
        ForeignKey("ventas.id", ondelete="SET NULL"), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    producto: Mapped[Producto] = relationship(lazy="joined")

    @property
    def nombre_producto(self) -> str:
        return self.producto.nombre if self.producto else ""
