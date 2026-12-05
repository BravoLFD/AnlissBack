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


class Producto(Base):
    __tablename__ = "productos"
    __table_args__ = (
        CheckConstraint("costo >= 0", name="ck_productos_costo_no_negativo"),
        CheckConstraint("precio >= 0", name="ck_productos_precio_no_negativo"),
        Index("ix_productos_habilitado_nombre", "habilitado", "nombre"),
        Index("ix_productos_categoria_id", "categoria_id"),
        UniqueConstraint("slug", name="uq_productos_slug"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160), nullable=False)
    # Identificador estable en la tienda (lo usan los carritos guardados).
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    resumen: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    descripcion: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Una característica por línea.
    caracteristicas: Mapped[str] = mapped_column(Text, nullable=False, default="")
    insignia: Mapped[str | None] = mapped_column(String(40), nullable=True)
    nota_stock: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Opciones de una misma pieza (p. ej. «Monedero pequeño» con o sin corazón):
    # cada opción es un producto con su precio e inventario; la tienda agrupa los
    # que comparten `grupo` en una sola tarjeta y obliga a elegir la `opcion`.
    grupo: Mapped[str | None] = mapped_column(String(120), nullable=True)
    opcion: Mapped[str | None] = mapped_column(String(60), nullable=True)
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

    categoria: Mapped[Categoria] = relationship(back_populates="productos", lazy="joined")
    inventario: Mapped["Inventario | None"] = relationship(
        back_populates="producto", uselist=False, cascade="all, delete-orphan"
    )
    imagenes: Mapped[list["ImagenProducto"]] = relationship(
        back_populates="producto",
        cascade="all, delete-orphan",
        order_by="ImagenProducto.posicion",
        passive_deletes=True,
    )

    @property
    def lista_caracteristicas(self) -> list[str]:
        return [linea.strip() for linea in (self.caracteristicas or "").splitlines() if linea.strip()]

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
        return bool(self.habilitado) and self.existencia > 0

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
        if not self.imagenes:
            return None
        principal = next((imagen for imagen in self.imagenes if imagen.es_principal), None)
        seleccionada = principal or self.imagenes[0]
        return seleccionada.url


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
    def inventario_bajo(self) -> bool:
        return self.cantidad <= self.cantidad_minima


class Cliente(Base):
    """Clienta de Anliss. El teléfono (normalizado) es la clave natural."""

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
            "estado IN ('registrada', 'anulada')", name="ck_ventas_estado"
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
    estado: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=EstadoVenta.REGISTRADA.value,
        server_default=EstadoVenta.REGISTRADA.value,
    )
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
