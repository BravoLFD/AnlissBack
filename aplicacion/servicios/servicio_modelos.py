"""Productos tal como los ve el cliente (``ModeloProducto``) y sus variantes."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aplicacion.esquemas.comunes import Pagina
from aplicacion.esquemas.modelo import ModeloActualizar, ModeloCrear, ModeloSalida
from aplicacion.esquemas.producto import AtributosVariante, ProductoSalida
from aplicacion.modelos.catalogo import ModeloProducto
from aplicacion.nucleo.excepciones import ErrorConflicto, ErrorNoEncontrado
from aplicacion.repositorios.repositorio_categorias import RepositorioCategorias
from aplicacion.repositorios.repositorio_modelos import RepositorioModelos
from aplicacion.servicios.servicio_productos import ServicioProductos, nombre_variante
from aplicacion.utilidades.paginacion import calcular_paginas


class ServicioModelos:
    def __init__(self, bd: Session) -> None:
        self.bd = bd
        self.modelos = RepositorioModelos(bd)
        self.categorias = RepositorioCategorias(bd)
        self.variantes = ServicioProductos(bd)

    def obtener_modelo(self, modelo_id: int) -> ModeloProducto:
        modelo = self.modelos.obtener(modelo_id)
        if modelo is None:
            raise ErrorNoEncontrado("Producto no encontrado.")
        return modelo

    def obtener(self, modelo_id: int) -> ModeloSalida:
        return ModeloSalida.model_validate(self.obtener_modelo(modelo_id))

    def listar(
        self,
        *,
        busqueda: str | None = None,
        categoria_id: int | None = None,
        activo: bool | None = None,
        agotado: bool | None = None,
        orden: str = "vitrina",
        pagina: int = 1,
        tamano_pagina: int = 20,
    ) -> Pagina[ModeloSalida]:
        elementos, total = self.modelos.listar(
            busqueda=busqueda,
            categoria_id=categoria_id,
            activo=activo,
            agotado=agotado,
            orden=orden,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
        )
        return Pagina[ModeloSalida](
            elementos=[ModeloSalida.model_validate(item) for item in elementos],
            total=total,
            pagina=pagina,
            tamano_pagina=tamano_pagina,
            paginas=calcular_paginas(total, tamano_pagina),
        )

    def crear(self, datos: ModeloCrear) -> ModeloSalida:
        if self.categorias.obtener(datos.categoria_id) is None:
            raise ErrorNoEncontrado("La categoría seleccionada no existe.")
        if self.modelos.obtener_por_nombre(datos.nombre, datos.categoria_id):
            raise ErrorConflicto("Ya existe un producto con ese nombre en la categoría.")
        skus = [v.sku for v in datos.variantes if v.sku]
        if len(skus) != len(set(skus)):
            raise ErrorConflicto("Hay SKU repetidos entre las variantes.")
        try:
            modelo = ModeloProducto(
                nombre=datos.nombre,
                slug=self.variantes.slug_modelo_disponible(datos.slug or datos.nombre),
                resumen=datos.resumen,
                descripcion=datos.descripcion,
                caracteristicas="\n".join(datos.caracteristicas),
                insignia=datos.insignia,
                orden=datos.orden,
                categoria_id=datos.categoria_id,
                activo=datos.activo,
            )
            self.bd.add(modelo)
            self.bd.flush()
            for variante in datos.variantes:
                self.variantes.agregar_variante(modelo, variante)
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible registrar el producto.") from exc
        except Exception:
            self.bd.rollback()
            raise
        return self.obtener(modelo.id)

    def agregar_variante(self, modelo_id: int, datos: AtributosVariante) -> ProductoSalida:
        modelo = self.obtener_modelo(modelo_id)
        try:
            producto = self.variantes.agregar_variante(modelo, datos)
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible registrar la variante.") from exc
        except Exception:
            self.bd.rollback()
            raise
        return self.variantes.obtener(producto.id)

    def actualizar(self, modelo_id: int, datos: ModeloActualizar) -> ModeloSalida:
        modelo = self.obtener_modelo(modelo_id)
        cambios = datos.model_dump(exclude_unset=True)

        categoria_id = cambios.get("categoria_id") or modelo.categoria_id
        if "categoria_id" in cambios:
            if cambios["categoria_id"] is None or self.categorias.obtener(categoria_id) is None:
                raise ErrorNoEncontrado("La categoría seleccionada no existe.")
        nombre = cambios.get("nombre") or modelo.nombre
        if (nombre.strip().lower(), categoria_id) != (modelo.nombre.lower(), modelo.categoria_id):
            if self.modelos.obtener_por_nombre(nombre, categoria_id, excluir_id=modelo.id):
                raise ErrorConflicto("Ya existe un producto con ese nombre en la categoría.")
        if cambios.get("slug"):
            cambios["slug"] = self.variantes.slug_modelo_disponible(
                cambios["slug"], excluir_id=modelo.id
            )
        else:
            cambios.pop("slug", None)
        if "caracteristicas" in cambios:
            cambios["caracteristicas"] = "\n".join(cambios["caracteristicas"] or [])
        if cambios.get("nombre") is None:
            cambios.pop("nombre", None)

        for campo, valor in cambios.items():
            setattr(modelo, campo, valor)
        # Las variantes repiten el nombre y la categoría para reportes y filtros.
        for variante in modelo.variantes:
            variante.nombre = nombre_variante(
                modelo.nombre, variante.color, variante.material, variante.estilo
            )
            variante.categoria_id = modelo.categoria_id

        try:
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible actualizar el producto.") from exc
        except Exception:
            self.bd.rollback()
            raise
        return self.obtener(modelo.id)

    def eliminar(self, modelo_id: int) -> None:
        """Borra el producto con sus variantes, su stock y sus fotos asociadas.

        Solo se impide si alguna variante aparece en pedidos.
        """
        modelo = self.obtener_modelo(modelo_id)
        ids = [variante.id for variante in modelo.variantes]
        if self.variantes.tiene_pedidos(ids):
            raise ErrorConflicto(
                "Este producto tiene variantes en pedidos y no se puede eliminar. "
                "Para quitarlo de la tienda, apaga «Visible en la tienda» en sus datos."
            )
        try:
            self.variantes.borrar_movimientos(ids)
            for variante in list(modelo.variantes):
                self.bd.delete(variante)
            self.bd.flush()
            self.bd.delete(modelo)
            self.bd.commit()
        except IntegrityError as exc:
            self.bd.rollback()
            raise ErrorConflicto("No fue posible eliminar el producto.") from exc
        except Exception:
            self.bd.rollback()
            raise
