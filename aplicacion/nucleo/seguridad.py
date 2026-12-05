"""Utilidades criptográficas propias para credenciales y sesiones.

Se usa PBKDF2-HMAC-SHA256 de la biblioteca estándar para no incorporar una
dependencia adicional. Los token de sesión nunca se almacenan en texto plano:
solo se guarda su huella SHA-256.
"""

import base64
import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

# OWASP (2023) recomienda 600 000 iteraciones para PBKDF2-HMAC-SHA256.
ITERACIONES = 600_000


def _codificar(valor: bytes) -> str:
    return base64.urlsafe_b64encode(valor).decode("ascii").rstrip("=")


def _decodificar(valor: str) -> bytes:
    return base64.urlsafe_b64decode(valor + "=" * (-len(valor) % 4))


def generar_sal() -> str:
    """Devuelve una sal aleatoria codificada para almacenar en la base de datos."""
    return _codificar(secrets.token_bytes(16))


def hashear_contrasena(contrasena: str) -> str:
    """Deriva una contraseña con sal única y formato versionado."""
    sal = generar_sal()
    derivada = hashlib.pbkdf2_hmac(
        "sha256", contrasena.encode("utf-8"), _decodificar(sal), ITERACIONES
    )
    return f"pbkdf2_sha256${ITERACIONES}${sal}${_codificar(derivada)}"


def requiere_rehash(almacenada: str) -> bool:
    """True si el hash guardado usa menos iteraciones que las actuales.

    Permite subir el costo sin pedir a nadie que cambie la contraseña: el hash
    se recalcula la próxima vez que inicia sesión con la contraseña correcta.
    """
    try:
        algoritmo, iteraciones_texto, _sal, _derivada = almacenada.split("$", 3)
        return algoritmo != "pbkdf2_sha256" or int(iteraciones_texto) < ITERACIONES
    except (ValueError, TypeError):
        return True


def verificar_contrasena(contrasena: str, almacenada: str) -> bool:
    """Verifica una contraseña en tiempo constante sin revelar el motivo del fallo."""
    try:
        algoritmo, iteraciones_texto, sal, derivada = almacenada.split("$", 3)
        if algoritmo != "pbkdf2_sha256":
            return False
        iteraciones = int(iteraciones_texto)
        if iteraciones <= 0 or iteraciones > 1_000_000:
            return False
        calculada = hashlib.pbkdf2_hmac(
            "sha256",
            contrasena.encode("utf-8"),
            _decodificar(sal),
            iteraciones,
        )
        return hmac.compare_digest(calculada, _decodificar(derivada))
    except (ValueError, TypeError):
        return False


def generar_token(longitud_bytes: int = 32) -> str:
    return secrets.token_urlsafe(longitud_bytes)


def huella_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_iguales(primero: str | None, segundo: str | None) -> bool:
    if not primero or not segundo:
        return False
    return hmac.compare_digest(primero, segundo)


def ahora_utc() -> datetime:
    """Devuelve la hora UTC sin zona para uniformizar SQLite y PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def sin_zona(valor: datetime) -> datetime:
    """Normaliza fechas devueltas por la base de datos antes de compararlas."""
    if valor.tzinfo is None:
        return valor
    return valor.astimezone(timezone.utc).replace(tzinfo=None)


def expiracion_dentro(minutos: int) -> datetime:
    return ahora_utc() + timedelta(minutes=minutos)


class LimitadorAccesos:
    """Limitador en memoria de intentos fallidos de inicio de sesión.

    Es suficiente para una instancia única del backend. Si el servicio se
    ejecutara con varios procesos, el estado debe moverse a un almacén
    compartido; se documenta como observación de despliegue.
    """

    def __init__(self, maximo_intentos: int = 5, ventana_segundos: int = 900) -> None:
        self.maximo_intentos = maximo_intentos
        self.ventana_segundos = ventana_segundos
        self._intentos: dict[str, list[float]] = {}
        self._cerrojo = threading.Lock()

    def puede_intentar(self, clave: str) -> bool:
        ahora = time.monotonic()
        with self._cerrojo:
            self._limpiar(ahora)
            return len(self._intentos.get(clave, [])) < self.maximo_intentos

    def registrar_fallo(self, clave: str) -> None:
        ahora = time.monotonic()
        with self._cerrojo:
            self._limpiar(ahora)
            self._intentos.setdefault(clave, []).append(ahora)

    def reiniciar(self, clave: str) -> None:
        with self._cerrojo:
            self._intentos.pop(clave, None)

    def _limpiar(self, ahora: float) -> None:
        limite = ahora - self.ventana_segundos
        for clave in list(self._intentos):
            recientes = [momento for momento in self._intentos[clave] if momento > limite]
            if recientes:
                self._intentos[clave] = recientes
            else:
                del self._intentos[clave]


limitador_accesos = LimitadorAccesos()

# Tope por usuario sin importar la IP. La IP llega en X-Forwarded-For, que quien
# llame a la API directamente puede cambiar en cada intento; este segundo
# límite (más holgado) impide adivinar la contraseña rotando esa cabecera.
limitador_por_usuario = LimitadorAccesos(maximo_intentos=20)


def construir_clave_acceso(usuario: str, direccion_ip: str | None) -> str:
    """La IP se incluye como huella para no conservar datos personales innecesarios."""
    huella_ip = huella_token(direccion_ip or "desconocida")[:16]
    return f"{usuario.strip().lower()}|{huella_ip}"
