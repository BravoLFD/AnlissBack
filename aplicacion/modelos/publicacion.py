from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from aplicacion.nucleo.base_datos import Base


class Publicacion(Base):
    """Registro de cada publicación del catálogo estático de la tienda."""

    __tablename__ = "publicaciones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    huella: Mapped[str] = mapped_column(String(64), nullable=False)
    cantidad_productos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    destino: Mapped[str] = mapped_column(String(255), nullable=False)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Slugs que salieron como disponibles (JSON). Sirve para publicar solo
    # cuando un producto se agota o vuelve a tener unidades.
    disponibles: Mapped[str | None] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
