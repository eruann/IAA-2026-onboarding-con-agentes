"""Una misión puede apuntar a un puesto para decir con quién hablar

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-02

`quests.contact_position_id`: el puesto de la persona con la que hay que hablar
("almorzá con el referente de Logística"). Se resuelve con quien lo ocupe al mostrar
la misión (ver ADR 0016). La llena el seed desde `contact_position` de
data/quests.yaml, así que no hace falta migrar datos.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "quests",
        sa.Column(
            "contact_position_id",
            sa.Integer(),
            sa.ForeignKey(
                "positions.id", name="fk_quests_contact_position_id", ondelete="SET NULL"
            ),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_constraint("fk_quests_contact_position_id", "quests", type_="foreignkey")
    op.drop_column("quests", "contact_position_id")
