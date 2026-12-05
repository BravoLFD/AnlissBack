"""Activa Row Level Security en todas las tablas (solo PostgreSQL).

Supabase publica el esquema ``public`` en su API REST con la clave anónima.
Con RLS activo y sin políticas, esa API no puede leer ni escribir nada; el
backend se conecta con el rol dueño de las tablas y no se ve afectado.

Revision ID: a1f3c9e2b7d4
Revises: 62d7ee38cacc
"""

from typing import Sequence, Union

from alembic import op

revision: str = "a1f3c9e2b7d4"
down_revision: Union[str, None] = "62d7ee38cacc"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ACTIVAR = """
DO $$
DECLARE t record;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
  END LOOP;
END $$;
"""

_DESACTIVAR = _ACTIVAR.replace("ENABLE", "DISABLE")


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(_ACTIVAR)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(_DESACTIVAR)
