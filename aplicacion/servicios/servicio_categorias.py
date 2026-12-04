from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aplicacion.esquemas.categoria import (
    CategoriaActualizar,
    CategoriaCrear,
    CategoriaSalida,
)
from aplicacion.modelos.catalogo import Categoria
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado
from aplicacion.repositorios.repositorio_categorias import RepositorioCategorias
from aplicacion.utilidades.textos import generar_identificador_url


class ServicioCategorias:
    def __init__(self, bd: Session) -> None:
        self.bd = bd
        self.categorias = RepositorioCategorias(bd)

    def listar(
        self, *, solo_productos_habilitados: bool = False
    ) -> list[CategoriaSalida]:
        filas = self.categorias.listar_con_cantidades(
            solo_productos_habilitados=solo_productos_habilitados
        )
        return [self._serializar(categoria, cantidad) for categoria, cantidad in filas]

    def obtener(self, categoria_id: int) -> CategoriaSalida:
        categoria = self.categorias.obtener(categoria_id)
        if categoria is None:
            raise ErrorNoEncontrado("Categoría no encontrada.")
        return self._serializar(
            categoria, self.categorias.contar_productos(categoria.id)
        )

    def crear(self, datos: CategoriaCrear) -> CategoriaSalida:
        if self.categorias.obtener_por_nombre(datos.nombre):
            raise ErrorConflicto(
                "Ya existe una categoría con ese nombre."
            )
        identificador = generar_identificador_url(datos.nombre)
        if self.categorias.obtener_por_identificador(identificador):
            raise ErrorConflicto(
                "Ya existe una categoría con un nombre equivalente."
            )

        categoria = Categoria(
            nombre=datos.nombre,
            identificador_url=identificador,
            descripcion=datos.descripcion,
            orden=datos.orden,
        )
        self.bd.add(categoria)
        try:
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto(
                "No fue posible registrar la categoría."
            ) from exc
        return self.obtener(categoria.id)

    def actualizar(
        self, categoria_id: int, datos: CategoriaActualizar
    ) -> CategoriaSalida:
        categoria = self.categorias.obtener(categoria_id)
        if categoria is None:
            raise ErrorNoEncontrado("Categoría no encontrada.")

        cambios = datos.model_dump(exclude_unset=True)
        if "nombre" in cambios and cambios["nombre"]:
            nombre = cambios["nombre"].strip()
            duplicada = self.categorias.obtener_por_nombre(nombre)
            if duplicada is not None and duplicada.id != categoria.id:
                raise ErrorConflicto(
                    "Ya existe una categoría con ese nombre."
                )
            identificador = generar_identificador_url(nombre)
            equivalente = self.categorias.obtener_por_identificador(identificador)
            if equivalente is not None and equivalente.id != categoria.id:
                raise ErrorConflicto(
                    "Ya existe una categoría con un nombre equivalente."
                )
            categoria.nombre = nombre
            categoria.identificador_url = identificador
        if "descripcion" in cambios:
            categoria.descripcion = cambios["descripcion"]
        if cambios.get("orden") is not None:
            categoria.orden = cambios["orden"]

        try:
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto(
                "No fue posible actualizar la categoría."
            ) from exc
        return self.obtener(categoria.id)

    def eliminar(self, categoria_id: int) -> None:
        categoria = self.categorias.obtener(categoria_id)
        if categoria is None:
            raise ErrorNoEncontrado("Categoría no encontrada.")
        if self.categorias.contar_productos(categoria.id) > 0:
            raise ErrorConflicto(
                "No puedes eliminar una categoría que tiene productos asociados."
            )
        self.bd.delete(categoria)
        self.bd.commit()

    @staticmethod
    def _serializar(categoria: Categoria, cantidad_productos: int) -> CategoriaSalida:
        salida = CategoriaSalida.model_validate(categoria)
        return salida.model_copy(update={"cantidad_productos": cantidad_productos})
