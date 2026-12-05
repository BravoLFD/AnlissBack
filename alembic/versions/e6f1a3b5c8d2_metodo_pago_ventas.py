"""Medio de pago de cada venta: efectivo o transferencia.

La columna admite nulos: las ventas registradas antes quedan sin dato.

Revision ID: e6f1a3b5c8d2
Revises: d5e9f2b3a7c1
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e6f1a3b5c8d2"
down_revision: Union[str, None] = "d5e9f2b3a7c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("ventas", sa.Column("metodo_pago", sa.String(length=20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("ventas") as tabla:
        tabla.drop_column("metodo_pago")
