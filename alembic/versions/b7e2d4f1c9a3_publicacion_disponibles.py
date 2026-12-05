"""Guarda qué productos salieron disponibles en cada publicación.

Revision ID: b7e2d4f1c9a3
Revises: a1f3c9e2b7d4
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7e2d4f1c9a3"
down_revision: Union[str, None] = "a1f3c9e2b7d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("publicaciones") as tabla:
        tabla.add_column(sa.Column("disponibles", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("publicaciones") as tabla:
        tabla.drop_column("disponibles")
