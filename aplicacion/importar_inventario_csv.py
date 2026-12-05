"""Importa el inventario por SKU desde el CSV de la hoja «Inventario».

Formato esperado (las filas de resumen de arriba se ignoran)::

    Categoría,Producto,Color / diseño,Material,Estilo,Stock,Precio,Valor,SKU
    Neceseres,Neceser,Gris,Lona,Peludo,3,$15.000,$45.000,NEC-L-GRP

- Agrupa las filas por (Categoría, Producto): cada grupo es un producto y
  cada fila una variante con su SKU. Material o Estilo vacíos quedan en null.
- Crea las categorías y los productos que falten. Un SKU que ya existe no se
  toca (se informa): así el script se puede repetir sin duplicar inventario.
- El costo no viene en el archivo: queda en 0 para capturarlo en el panel.
- No hay fotos todavía: la tienda usa la imagen de relleno hasta que se suban.

Uso (sin --confirmar solo muestra lo que haría, sin guardar nada)::

    python -m aplicacion.importar_inventario_csv "Inventario.csv"
    python -m aplicacion.importar_inventario_csv "Inventario.csv" --confirmar
"""

import argparse
import csv
import re
import sys
from collections import OrderedDict
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select

from aplicacion.esquemas.producto import AtributosVariante, normalizar_sku
from aplicacion.modelos import Categoria, ModeloProducto, Producto
from aplicacion.nucleo.base_datos import SesionLocal
from aplicacion.nucleo.excepciones import ErrorAplicacion
from aplicacion.servicios.servicio_productos import ServicioProductos
from aplicacion.utilidades.textos import generar_identificador_url

ENCABEZADO = ("categoría", "producto", "color / diseño", "material", "estilo", "stock", "precio")


@dataclass
class Fila:
    numero: int
    categoria: str
    producto: str
    color: str | None
    material: str | None
    estilo: str | None
    stock: int
    precio: int
    valor: int | None
    sku: str


def _texto(valor: str | None) -> str | None:
    limpio = re.sub(r"\s+", " ", (valor or "").strip())
    return limpio or None


def _pesos(valor: str | None) -> int | None:
    """«$15.000» → 15000. Pesos sin decimales."""
    digitos = re.sub(r"\D", "", valor or "")
    return int(digitos) if digitos else None


def leer_csv(ruta: Path) -> tuple[list[Fila], list[str]]:
    errores: list[str] = []
    filas: list[Fila] = []
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = list(csv.reader(archivo))

    inicio = next(
        (
            i
            for i, fila in enumerate(lector)
            if tuple(c.strip().lower() for c in fila[: len(ENCABEZADO)]) == ENCABEZADO
        ),
        None,
    )
    if inicio is None:
        return [], ["No encontré el encabezado «Categoría, Producto, Color / diseño, …»."]
    columnas = [c.strip().lower() for c in lector[inicio]]
    indice = {nombre: columnas.index(nombre) for nombre in columnas}

    def celda(fila, nombre):
        posicion = indice.get(nombre)
        return fila[posicion] if posicion is not None and posicion < len(fila) else ""

    for numero, fila in enumerate(lector[inicio + 1 :], start=inicio + 2):
        if not any(c.strip() for c in fila):
            continue
        categoria, producto = _texto(celda(fila, "categoría")), _texto(celda(fila, "producto"))
        stock, precio = _pesos(celda(fila, "stock")), _pesos(celda(fila, "precio"))
        try:
            sku = normalizar_sku(celda(fila, "sku"))
        except ValueError as exc:
            errores.append(f"Fila {numero}: {exc}")
            continue
        faltan = [
            nombre
            for nombre, valor in (
                ("Categoría", categoria), ("Producto", producto), ("Stock", stock),
                ("Precio", precio), ("SKU", sku),
            )
            if valor is None
        ]
        if faltan:
            errores.append(f"Fila {numero}: falta {', '.join(faltan)}.")
            continue
        filas.append(
            Fila(
                numero=numero,
                categoria=categoria,
                producto=producto,
                color=_texto(celda(fila, "color / diseño")),
                material=_texto(celda(fila, "material")),
                estilo=_texto(celda(fila, "estilo")),
                stock=stock,
                precio=precio,
                valor=_pesos(celda(fila, "valor")),
                sku=sku,
            )
        )

    vistos: dict[str, int] = {}
    for fila in filas:
        if fila.sku in vistos:
            errores.append(f"Fila {fila.numero}: el SKU {fila.sku} se repite (fila {vistos[fila.sku]}).")
        vistos.setdefault(fila.sku, fila.numero)
        if fila.valor is not None and fila.valor != fila.stock * fila.precio:
            errores.append(
                f"Fila {fila.numero} ({fila.sku}): Valor {fila.valor} ≠ Stock × Precio "
                f"({fila.stock * fila.precio})."
            )
    return filas, errores


def importar(bd, filas: list[Fila]) -> dict:
    servicio = ServicioProductos(bd)
    resumen = {"categorias": [], "productos": [], "variantes": 0, "unidades": 0, "omitidas": []}

    grupos: OrderedDict[tuple[str, str], list[Fila]] = OrderedDict()
    for fila in filas:
        grupos.setdefault((fila.categoria, fila.producto), []).append(fila)

    orden_categoria = (bd.scalar(select(func.max(Categoria.orden))) or 0) + 1
    orden_modelo = (bd.scalar(select(func.max(ModeloProducto.orden))) or 0) + 1
    for (nombre_categoria, nombre_producto), variantes in grupos.items():
        categoria = bd.scalar(
            select(Categoria).where(func.lower(Categoria.nombre) == nombre_categoria.lower())
        )
        if categoria is None:
            categoria = Categoria(
                nombre=nombre_categoria,
                identificador_url=generar_identificador_url(nombre_categoria),
                orden=orden_categoria,
            )
            orden_categoria += 1
            bd.add(categoria)
            bd.flush()
            resumen["categorias"].append(nombre_categoria)

        modelo = bd.scalar(
            select(ModeloProducto).where(
                func.lower(ModeloProducto.nombre) == nombre_producto.lower(),
                ModeloProducto.categoria_id == categoria.id,
            )
        )
        if modelo is None:
            modelo = ModeloProducto(
                nombre=nombre_producto,
                slug=servicio.slug_modelo_disponible(nombre_producto),
                categoria_id=categoria.id,
                orden=orden_modelo,
                activo=True,
            )
            orden_modelo += 1
            bd.add(modelo)
            bd.flush()
            resumen["productos"].append(nombre_producto)

        for fila in variantes:
            if bd.scalar(select(Producto.id).where(func.upper(Producto.sku) == fila.sku)):
                resumen["omitidas"].append(f"{fila.sku} (ya existe)")
                continue
            servicio.agregar_variante(
                modelo,
                AtributosVariante(
                    sku=fila.sku,
                    color=fila.color,
                    material=fila.material,
                    estilo=fila.estilo,
                    precio=Decimal(fila.precio),
                    costo=Decimal(0),
                    existencia_inicial=fila.stock,
                ),
            )
            resumen["variantes"] += 1
            resumen["unidades"] += fila.stock
    return resumen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("ruta", type=Path, help="Archivo CSV exportado de la hoja «Inventario».")
    parser.add_argument("--confirmar", action="store_true", help="Guarda los cambios.")
    args = parser.parse_args(argv)

    filas, errores = leer_csv(args.ruta)
    if errores:
        print("El archivo tiene problemas; no se importó nada:")
        for error in errores:
            print(f"  - {error}")
        return 1

    with SesionLocal() as bd:
        try:
            resumen = importar(bd, filas)
        except ErrorAplicacion as exc:
            bd.rollback()
            print(f"No se importó nada: {exc}")
            return 1
        if args.confirmar:
            bd.commit()
        else:
            bd.rollback()

    valor = sum(f.stock * f.precio for f in filas)
    print("Importación guardada." if args.confirmar else "Simulación (sin guardar). Usa --confirmar para importar.")
    print(f"  Filas leídas: {len(filas)} · Unidades: {sum(f.stock for f in filas)} · Valor: ${valor:,}".replace(",", "."))
    print(f"  Categorías nuevas: {', '.join(resumen['categorias']) or 'ninguna'}")
    print(f"  Productos nuevos ({len(resumen['productos'])}): {', '.join(resumen['productos']) or 'ninguno'}")
    print(f"  Variantes nuevas: {resumen['variantes']} · Unidades cargadas: {resumen['unidades']}")
    if resumen["omitidas"]:
        print(f"  Omitidas: {', '.join(resumen['omitidas'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
