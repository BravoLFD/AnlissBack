"""Fechas del negocio.

Anliss opera en Colombia: un «día» del negocio va de 00:00 a 24:00 en
America/Bogota (UTC−5, sin horario de verano). Las marcas de tiempo se guardan
en UTC; los filtros por fecha convierten el día local a su rango UTC para que
lo registrado después de las 19:00 no caiga en el día siguiente.
"""

from datetime import date, datetime, time, timedelta, timezone

NOMBRE_ZONA_NEGOCIO = "America/Bogota"

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZONA_NEGOCIO = ZoneInfo(NOMBRE_ZONA_NEGOCIO)
    except ZoneInfoNotFoundError:  # pragma: no cover - sin base de zonas (Windows sin tzdata)
        ZONA_NEGOCIO = timezone(timedelta(hours=-5), NOMBRE_ZONA_NEGOCIO)
except ImportError:  # pragma: no cover
    ZONA_NEGOCIO = timezone(timedelta(hours=-5), NOMBRE_ZONA_NEGOCIO)


def hoy_negocio() -> date:
    """Fecha actual en la zona del negocio (no la del servidor)."""
    return datetime.now(ZONA_NEGOCIO).date()


def inicio_dia_utc(fecha: date) -> datetime:
    """Instante UTC en que empieza `fecha` en la zona del negocio."""
    return datetime.combine(fecha, time.min, tzinfo=ZONA_NEGOCIO).astimezone(
        timezone.utc
    )


def limites_rango_fechas(
    fecha_desde: date | None, fecha_hasta: date | None
) -> tuple[datetime | None, datetime | None]:
    """Devuelve un inicio inclusivo y un fin exclusivo (en UTC) para filtros
    por fecha expresados en días del negocio."""
    inicio = inicio_dia_utc(fecha_desde) if fecha_desde is not None else None
    fin = (
        inicio_dia_utc(fecha_hasta + timedelta(days=1))
        if fecha_hasta is not None
        else None
    )
    return inicio, fin
