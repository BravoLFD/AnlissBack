from datetime import datetime

from aplicacion.esquemas.comunes import ModeloORM


class EstadoPublicacion(ModeloORM):
    configurado: bool
    hay_cambios: bool
    cantidad_productos: int
    ultima_publicacion: datetime | None = None
    ultimo_commit: str | None = None


class ResultadoPublicacion(ModeloORM):
    cantidad_productos: int
    commit_sha: str | None = None
    publicado_en: datetime
    mensaje: str
