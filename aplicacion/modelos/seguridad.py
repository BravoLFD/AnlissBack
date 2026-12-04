"""Modelos del administrador único y de sus sesiones autenticadas."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from aplicacion.nucleo.base_datos import Base


class Administrador(Base):
    __tablename__ = "administradores"
    __table_args__ = (
        UniqueConstraint("usuario", name="uq_administradores_usuario"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario: Mapped[str] = mapped_column(String(80), nullable=False)
    contrasena_hash: Mapped[str] = mapped_column(Text, nullable=False)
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


class SesionAdministrador(Base):
    """Sesión válida del panel. El token se conserva únicamente como huella."""

    __tablename__ = "sesiones_administrador"
    __table_args__ = (
        Index("ix_sesiones_administrador_administrador", "administrador_id"),
        Index("ix_sesiones_administrador_expira", "expira_en"),
        UniqueConstraint(
            "huella_token", name="uq_sesiones_administrador_huella_token"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    administrador_id: Mapped[int] = mapped_column(
        ForeignKey(
            "administradores.id",
            ondelete="CASCADE",
            name="fk_sesiones_administrador_administrador_id_administradores",
        ),
        nullable=False,
    )
    huella_token: Mapped[str] = mapped_column(String(64), nullable=False)
    huella_csrf: Mapped[str] = mapped_column(String(64), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expira_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    cerrada_en: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    activa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
