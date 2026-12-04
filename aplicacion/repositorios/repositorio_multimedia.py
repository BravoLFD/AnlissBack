from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from aplicacion.modelos.multimedia import ImagenProducto, RecursoMultimedia


class RepositorioMultimedia:
    def __init__(self, bd: Session) -> None:
        self.bd = bd

    def obtener(self, recurso_id: int) -> RecursoMultimedia | None:
        return self.bd.get(RecursoMultimedia, recurso_id)

    def listar(
        self,
        *,
        tipo_recurso: str | None = None,
        carpeta: str | None = None,
        busqueda: str | None = None,
        pagina: int = 1,
        tamano_pagina: int = 24,
    ) -> tuple[list[RecursoMultimedia], int]:
        condiciones = []
        if tipo_recurso:
            condiciones.append(RecursoMultimedia.tipo_recurso == tipo_recurso)
        if carpeta:
            condiciones.append(RecursoMultimedia.carpeta == carpeta)
        if busqueda:
            patron = f"%{busqueda.strip()}%"
            condiciones.append(
                or_(
                    RecursoMultimedia.identificador_publico.ilike(patron),
                    RecursoMultimedia.texto_alternativo.ilike(patron),
                    RecursoMultimedia.nombre_archivo_original.ilike(patron),
                )
            )

        consulta = select(RecursoMultimedia)
        consulta_conteo = select(func.count(RecursoMultimedia.id))
        if condiciones:
            consulta = consulta.where(*condiciones)
            consulta_conteo = consulta_conteo.where(*condiciones)

        total = int(self.bd.scalar(consulta_conteo) or 0)
        elementos = list(
            self.bd.scalars(
                consulta.order_by(RecursoMultimedia.creado_en.desc())
                .offset((pagina - 1) * tamano_pagina)
                .limit(tamano_pagina)
            ).all()
        )
        return elementos, total

    # Imágenes de producto ------------------------------------------------
    def obtener_imagen_producto(self, imagen_id: int) -> ImagenProducto | None:
        return self.bd.get(ImagenProducto, imagen_id)

    def listar_imagenes_producto(
        self, producto_id: int | None = None
    ) -> list[ImagenProducto]:
        consulta = select(ImagenProducto).order_by(
            ImagenProducto.producto_id.asc(), ImagenProducto.posicion.asc()
        )
        if producto_id is not None:
            consulta = consulta.where(ImagenProducto.producto_id == producto_id)
        return list(self.bd.scalars(consulta).all())

    def siguiente_posicion_imagen_producto(self, producto_id: int) -> int:
        actual = self.bd.scalar(
            select(func.max(ImagenProducto.posicion)).where(
                ImagenProducto.producto_id == producto_id
            )
        )
        return int(actual) + 1 if actual is not None else 0
