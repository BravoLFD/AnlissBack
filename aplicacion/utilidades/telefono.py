import re


def normalizar_telefono(telefono: str | None) -> str | None:
    """Deja solo dígitos y quita el indicativo de Colombia (57) en celulares.

    «+57 300 123 4567», «573001234567» y «300 123 4567» quedan como
    «3001234567», así la misma clienta no se registra dos veces.
    """
    if telefono is None:
        return None
    digitos = re.sub(r"\D", "", telefono)
    if len(digitos) == 12 and digitos.startswith("57"):
        digitos = digitos[2:]
    return digitos or None
