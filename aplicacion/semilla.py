"""Importa el catálogo actual de la tienda a la base de datos.

Lee ``datos_semilla.json`` (exportado de ``tienda/js/products.js``) y crea las
categorías y los productos que aún no existan (se comparan por slug), con su
inventario y sus imágenes. Las imágenes que ya están en la tienda
(``assets/...``) se registran como recursos locales: se publican tal cual hasta
que se reemplacen por fotos subidas a Cloudinary.

Los costos inician en cero (captúralos en el panel para ver la utilidad). Los
productos marcados como disponibles inician con 1 unidad para que la tienda los
siga mostrando igual; ajusta el inventario real en el panel.

    python -m aplicacion.semilla             # crea los que falten
    python -m aplicacion.semilla --si-vacia  # solo si no hay ningún producto
"""

import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from aplicacion.modelos import (
    Categoria,
    ImagenProducto,
    Inventario,
    ModeloProducto,
    Producto,
    RecursoMultimedia,
)
from aplicacion.nucleo.base_datos import SesionLocal
from aplicacion.utilidades.textos import generar_identificador_url

RUTA_DATOS = Path(__file__).with_name("datos_semilla.json")


def _slug_modelo(bd, nombre: str) -> str:
    raiz = generar_identificador_url(nombre) or "producto"
    candidato, n = raiz, 2
    while bd.scalar(select(ModeloProducto.id).where(ModeloProducto.slug == candidato)):
        candidato = f"{raiz}-{n}"
        n += 1
    return candidato


def cargar(bd) -> int:
    datos = json.loads(RUTA_DATOS.read_text(encoding="utf-8"))
    categorias: dict[str, Categoria] = {}
    creados = 0

    for orden_categoria, nombre in enumerate(dict.fromkeys(p["category"] for p in datos)):
        categoria = bd.scalar(select(Categoria).where(Categoria.nombre == nombre))
        if categoria is None:
            categoria = Categoria(
                nombre=nombre,
                identificador_url=generar_identificador_url(nombre),
                orden=orden_categoria,
            )
            bd.add(categoria)
            bd.flush()
        categorias[nombre] = categoria

    for orden, item in enumerate(datos):
        if bd.scalar(select(Producto).where(Producto.slug == item["id"])):
            continue
        categoria = categorias[item["category"]]
        # Las piezas con «group/option» comparten producto; la opción es el estilo.
        nombre_modelo = item.get("group") or item["name"]
        estilo = item.get("option") if item.get("group") else None
        modelo = bd.scalar(
            select(ModeloProducto).where(
                ModeloProducto.nombre == nombre_modelo,
                ModeloProducto.categoria_id == categoria.id,
            )
        )
        if modelo is None:
            modelo = ModeloProducto(
                nombre=nombre_modelo,
                slug=_slug_modelo(bd, nombre_modelo),
                resumen=item.get("summary") or "",
                descripcion=item.get("description") or "",
                caracteristicas="\n".join(item.get("features") or []),
                insignia=item.get("badge") or None,
                orden=orden,
                categoria=categoria,
                activo=True,
            )
            bd.add(modelo)
            bd.flush()
        producto = Producto(
            modelo=modelo,
            sku=item["id"].upper()[:40],
            estilo=estilo,
            nombre=f"{nombre_modelo} · {estilo}" if estilo else item["name"],
            slug=item["id"],
            orden=orden,
            costo=Decimal("0"),
            precio=Decimal(str(item["price"])),
            categoria=categoria,
            habilitado=True,
        )
        producto.inventario = Inventario(
            cantidad=1 if item.get("available") else 0, cantidad_minima=0
        )
        bd.add(producto)
        bd.flush()

        usados = {imagen.recurso_id for imagen in modelo.imagenes}
        for posicion, ruta in enumerate(item.get("images") or []):
            recurso = bd.scalar(
                select(RecursoMultimedia).where(
                    RecursoMultimedia.identificador_publico == f"local:{ruta}"
                )
            )
            if recurso is None:
                recurso = RecursoMultimedia(
                    identificador_publico=f"local:{ruta}",
                    url=ruta,
                    tipo_recurso="imagen",
                    formato=ruta.rsplit(".", 1)[-1],
                    carpeta="productos",
                    nombre_archivo_original=ruta.rsplit("/", 1)[-1],
                    texto_alternativo=item["name"],
                )
                bd.add(recurso)
                bd.flush()
            if recurso.id in usados:
                continue
            usados.add(recurso.id)
            modelo.imagenes.append(
                ImagenProducto(
                    recurso_id=recurso.id,
                    posicion=posicion,
                    es_principal=posicion == 0 and not modelo.imagenes,
                )
            )
        bd.flush()
        creados += 1

    bd.commit()
    return creados


def main() -> None:
    import sys

    with SesionLocal() as bd:
        # Con --si-vacia (lo usa el build de Render) solo se importa cuando la
        # base no tiene ningún producto: así un producto borrado en el panel no
        # reaparece en el siguiente despliegue.
        if "--si-vacia" in sys.argv and bd.scalar(select(Producto.id).limit(1)):
            print("La base ya tiene productos: no se importa el catálogo.")
            return
        creados = cargar(bd)
    print(f"Catálogo importado: {creados} productos nuevos.")


if __name__ == "__main__":
    main()
