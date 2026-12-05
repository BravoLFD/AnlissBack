from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from aplicacion.nucleo.base_datos import Base

if TYPE_CHECKING:
    from aplicacion.modelos.catalogo import ModeloProducto


class RecursoMultimedia(Base):
    """Metadatos de un recurso almacenado en Cloudinary.

    Los archivos nunca se guardan en PostgreSQL; solo sus referencias y datos
    descriptivos.
    """

    __tablename__ = "recursos_multimedia"
    __table_args__ = (
        CheckConstraint(
            "tipo_recurso IN ('imagen', 'video')",
            name="ck_recursos_multimedia_tipo",
        ),
        Index("ix_recursos_multimedia_tipo_carpeta", "tipo_recurso", "carpeta"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    identificador_publico: Mapped[str] = mapped_column(
        String(255), nullable=False, unique=True
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    tipo_recurso: Mapped[str] = mapped_column(String(20), nullable=False)
    formato: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ancho: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alto: Mapped[int | None] = mapped_column(Integer, nullable=True)
    carpeta: Mapped[str | None] = mapped_column(String(120), nullable=True)
    nombre_archivo_original: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    texto_alternativo: Mapped[str | None] = mapped_column(String(255), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    vinculos_productos: Mapped[list["ImagenProducto"]] = relationship(
        back_populates="recurso", passive_deletes=True
    )


class ImagenProducto(Base):
    """Foto de un producto (modelo). Con ``color`` vacío es una foto general;
    con color, se muestra cuando el cliente elige una variante de ese color."""

    __tablename__ = "imagenes_producto"
    __table_args__ = (
        UniqueConstraint(
            "modelo_id", "recurso_id", name="uq_imagenes_modelo_recurso"
        ),
        Index("ix_imagenes_modelo_posicion", "modelo_id", "posicion"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    modelo_id: Mapped[int] = mapped_column(
        ForeignKey("modelos_producto.id", ondelete="CASCADE"), nullable=False
    )
    color: Mapped[str | None] = mapped_column(String(60), nullable=True)
    recurso_id: Mapped[int] = mapped_column(
        ForeignKey("recursos_multimedia.id", ondelete="CASCADE"), nullable=False
    )
    posicion: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    es_principal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    modelo: Mapped["ModeloProducto"] = relationship(back_populates="imagenes")
    recurso: Mapped[RecursoMultimedia] = relationship(
        back_populates="vinculos_productos", lazy="joined"
    )

    @property
    def url(self) -> str:
        return self.recurso.url

    @property
    def texto_alternativo(self) -> str | None:
        return self.recurso.texto_alternativo

    @property
    def nombre_modelo(self) -> str:
        return self.modelo.nombre if self.modelo else ""
