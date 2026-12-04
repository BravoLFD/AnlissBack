from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from aplicacion.nucleo.configuracion import configuracion


class Base(DeclarativeBase):
    pass


def _crear_motor():
    es_sqlite = configuracion.URL_BASE_DATOS.startswith("sqlite")
    argumentos_conexion = {"check_same_thread": False} if es_sqlite else {}
    parametros = {
        "pool_pre_ping": True,
        "echo": configuracion.ECO_SQL,
        "connect_args": argumentos_conexion,
    }
    if not es_sqlite:
        parametros["pool_recycle"] = configuracion.RECICLAR_CONEXIONES
    return create_engine(configuracion.URL_BASE_DATOS, **parametros)


motor = _crear_motor()
SesionLocal = sessionmaker(
    bind=motor,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


if configuracion.URL_BASE_DATOS.startswith("sqlite"):

    @event.listens_for(Engine, "connect")
    def _habilitar_claves_foraneas_sqlite(conexion_bdapi, _registro_conexion) -> None:
        cursor = conexion_bdapi.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def obtener_bd() -> Generator[Session, None, None]:
    sesion = SesionLocal()
    try:
        yield sesion
    finally:
        sesion.close()
