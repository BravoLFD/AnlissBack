from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from aplicacion.modelos import *  # noqa: F401,F403 - registra todas las tablas
from aplicacion.nucleo.base_datos import Base
from aplicacion.nucleo.configuracion import configuracion

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# ConfigParser interpreta '%': se escapa para contraseñas codificadas (%40, %23…).
config.set_main_option("sqlalchemy.url", configuracion.URL_BASE_DATOS.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Ejecuta las migraciones sin abrir una conexión."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Ejecuta las migraciones contra la base de datos configurada."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
