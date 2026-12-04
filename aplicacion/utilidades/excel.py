"""Libros de Excel (.xlsx) para exportar e importar datos del panel.

Se usa openpyxl. Los libros llevan encabezados con estilo, fila congelada,
filtros y anchos de columna razonables para que se lean bien al abrirlos.
"""

from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from aplicacion.nucleo.excepciones import ErrorValidacion
from aplicacion.utilidades.fechas import ZONA_NEGOCIO, hoy_negocio

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORMATO_MONEDA = '"$" #,##0'
FORMATO_FECHA_HORA = "dd/mm/yyyy hh:mm"
FORMATO_ENTERO = "#,##0"
TAMANO_MAXIMO_IMPORTACION = 2 * 1024 * 1024  # 2 MB

_RELLENO_ENCABEZADO = PatternFill("solid", fgColor="722F3E")
_RELLENO_EDITABLE = PatternFill("solid", fgColor="9C866F")
_FUENTE_ENCABEZADO = Font(bold=True, color="FFFFFF")
_BORDE_INFERIOR = Border(bottom=Side(style="thin", color="E7C3BC"))


@dataclass(frozen=True)
class Columna:
    titulo: str
    ancho: int = 14
    formato: str | None = None
    editable: bool = False


def normalizar_titulo(texto: Any) -> str:
    """«Mínimo » → «minimo»: compara encabezados sin tildes ni mayúsculas."""
    sin_tildes = unicodedata.normalize("NFKD", str(texto or ""))
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().split())


def fecha_local(valor: datetime | None) -> datetime | None:
    """Excel no admite zona horaria: se escribe la hora local del negocio."""
    if valor is None:
        return None
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=timezone.utc)
    return valor.astimezone(ZONA_NEGOCIO).replace(tzinfo=None)


def nombre_archivo(prefijo: str) -> str:
    return f"{prefijo}-{hoy_negocio().isoformat()}.xlsx"


def agregar_hoja(
    libro: Workbook,
    titulo: str,
    columnas: list[Columna],
    filas: Iterable[Iterable[Any]],
    *,
    primera: bool = False,
) -> Worksheet:
    hoja = libro.active if primera else libro.create_sheet()
    hoja.title = titulo
    hoja.append([columna.titulo for columna in columnas])
    for indice, columna in enumerate(columnas, start=1):
        celda = hoja.cell(row=1, column=indice)
        celda.font = _FUENTE_ENCABEZADO
        celda.fill = _RELLENO_EDITABLE if columna.editable else _RELLENO_ENCABEZADO
        celda.alignment = Alignment(vertical="center", wrap_text=True)
        celda.border = _BORDE_INFERIOR
        hoja.column_dimensions[get_column_letter(indice)].width = columna.ancho
    hoja.row_dimensions[1].height = 22

    cantidad = 0
    for fila in filas:
        hoja.append(list(fila))
        cantidad += 1
    for indice, columna in enumerate(columnas, start=1):
        if columna.formato:
            for (celda,) in hoja.iter_rows(
                min_row=2, max_row=cantidad + 1, min_col=indice, max_col=indice
            ):
                celda.number_format = columna.formato

    hoja.freeze_panes = "A2"
    if cantidad:
        hoja.auto_filter.ref = (
            f"A1:{get_column_letter(len(columnas))}{cantidad + 1}"
        )
    return hoja


def libro_a_bytes(libro: Workbook) -> bytes:
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def leer_hoja_importacion(contenido: bytes, nombre_hoja: str) -> Worksheet:
    """Abre un .xlsx subido y devuelve la hoja indicada (o la primera)."""
    if not contenido:
        raise ErrorValidacion("El archivo está vacío.")
    if len(contenido) > TAMANO_MAXIMO_IMPORTACION:
        raise ErrorValidacion("El archivo supera el máximo de 2 MB.")
    # Un .xlsx es un ZIP: comprobar la firma evita procesar otros formatos.
    if not contenido.startswith(b"PK\x03\x04"):
        raise ErrorValidacion(
            "El archivo no es un Excel .xlsx. Si lo tienes en .xls o .csv, "
            "ábrelo en Excel y guárdalo como «Libro de Excel (.xlsx)»."
        )
    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as error:  # openpyxl lanza varios tipos distintos
        raise ErrorValidacion(
            "No fue posible leer el archivo. Verifica que sea un Excel .xlsx válido."
        ) from error
    if nombre_hoja in libro.sheetnames:
        return libro[nombre_hoja]
    return libro.worksheets[0]


def a_entero(valor: Any) -> int | None:
    """Convierte la celda a entero. None si está vacía; ValueError si no es válida."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, bool) or isinstance(valor, (date, datetime)):
        raise ValueError
    if isinstance(valor, (int, float)):
        numero = float(valor)
    else:
        texto = str(valor).strip().replace(".", "").replace(",", ".")
        numero = float(texto)
    if not numero.is_integer():
        raise ValueError
    return int(numero)
