"""Crea las tablas de la red informal (nodes y edges)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-16

Otros PRs abiertos también traen una 0004 (#41, #42): antes de mergear, rebase sobre
main y renumerar esta para que siga a la última (el CI controla que haya una sola
cabeza). El grafo que había en data/informal_network.json no se importa acá: se trae
con `python -m onboarding.knowledge.informal_network importar-json` (ADR 0015).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "nodes",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("attributes", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("position", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.CheckConstraint(
            "type IN ('person', 'area', 'topic', 'process', 'conflict')",
            name="ck_nodes_type",
        ),
    )
    op.create_table(
        "edges",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column(
            "source_id",
            sa.Text(),
            sa.ForeignKey("nodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("relation", sa.String(length=30), nullable=False),
        sa.Column(
            "target_id",
            sa.Text(),
            sa.ForeignKey("nodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("criticality", sa.String(length=10), nullable=True),
        sa.Column("status", sa.SmallInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("exclusive", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("inferred", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("weight", sa.Float(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("history", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "relation IN ('knows_about', 'introduced', 'belongs_to', 'owns_process', "
            "'works_with', 'contradicts', 'may_be_same')",
            name="ck_edges_relation",
        ),
        sa.CheckConstraint(
            "criticality IS NULL OR criticality IN ('high', 'medium', 'low')",
            name="ck_edges_criticality",
        ),
        sa.CheckConstraint("status IN (0, 1, 2)", name="ck_edges_status"),
    )
    op.create_index(
        "ix_edges_source_relation_target", "edges", ["source_id", "relation", "target_id"]
    )
    op.create_index("ix_edges_target_id", "edges", ["target_id"])


def downgrade() -> None:
    op.drop_index("ix_edges_target_id", table_name="edges")
    op.drop_index("ix_edges_source_relation_target", table_name="edges")
    op.drop_table("edges")
    op.drop_table("nodes")
