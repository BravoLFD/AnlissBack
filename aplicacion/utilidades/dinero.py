from decimal import Decimal, ROUND_HALF_UP

DOS_DECIMALES = Decimal("0.01")


def a_dinero(valor: Decimal | int | float | str) -> Decimal:
    """Normaliza un valor monetario a dos decimales con redondeo comercial."""
    return Decimal(str(valor)).quantize(DOS_DECIMALES, rounding=ROUND_HALF_UP)
