from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aplicacion.modelos.catalogo import Categoria, Producto


class RepositorioCategorias:
    def __init__(self, bd: Session) -> None:
        self.bd = bd

    def obtener(self, categoria_id: int) -> Categoria | None:
        return self.bd.get(Categoria, categoria_id)

    def obtener_por_nombre(self, nombre: str) -> Categoria | None:
        return self.bd.scalar(
            select(Categoria).where(
                func.lower(Categoria.nombre) == nombre.strip().lower()
            )
        )

    def obtener_por_identificador(self, identificador_url: str) -> Categoria | None:
        return self.bd.scalar(
            select(Categoria).where(Categoria.identificador_url == identificador_url)
        )

    def listar_con_cantidades(
        self, *, solo_productos_habilitados: bool = False
    ) -> list[tuple[Categoria, int]]:
        consulta_conteo = select(
            Producto.categoria_id,
            func.count(Producto.id).label("cantidad_productos"),
        )
        if solo_productos_habilitados:
            consulta_conteo = consulta_conteo.where(Producto.habilitado.is_(True))
        subconsulta = consulta_conteo.group_by(Producto.categoria_id).subquery()

        consulta = (
            select(
                Categoria,
                func.coalesce(subconsulta.c.cantidad_productos, 0),
            )
            .outerjoin(subconsulta, subconsulta.c.categoria_id == Categoria.id)
            .order_by(Categoria.orden.asc(), func.lower(Categoria.nombre).asc())
        )

        return [(fila[0], int(fila[1])) for fila in self.bd.execute(consulta).all()]

    def contar_productos(self, categoria_id: int) -> int:
        return int(
            self.bd.scalar(
                select(func.count(Producto.id)).where(
                    Producto.categoria_id == categoria_id
                )
            )
            or 0
        )
