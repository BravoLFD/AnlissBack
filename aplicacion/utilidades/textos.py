import re
import unicodedata


def generar_identificador_url(valor: str) -> str:
    normalizado = unicodedata.normalize("NFKD", valor)
    valor_ascii = normalizado.encode("ascii", "ignore").decode("ascii")
    identificador = re.sub(r"[^a-zA-Z0-9]+", "-", valor_ascii).strip("-").lower()
    return identificador or "categoria"
