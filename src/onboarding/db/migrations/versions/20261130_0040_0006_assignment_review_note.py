"""Guarda en la asignación lo que dijo el agente al revisar la evidencia

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("quest_assignments", sa.Column("review_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("quest_assignments", "review_note")
