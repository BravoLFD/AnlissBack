"""Opciones de una misma pieza: grupo y opción del producto.

Revision ID: c4d8e1a2f6b5
Revises: b7e2d4f1c9a3
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4d8e1a2f6b5"
down_revision: Union[str, None] = "b7e2d4f1c9a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("productos") as tabla:
        tabla.add_column(sa.Column("grupo", sa.String(length=120), nullable=True))
        tabla.add_column(sa.Column("opcion", sa.String(length=60), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("productos") as tabla:
        tabla.drop_column("opcion")
        tabla.drop_column("grupo")
