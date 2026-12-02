"""Personas con legajo y puestos: el organigrama y quién aprueba pasan a los puestos

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02

Ver ADR 0016. Si #41 o #55 entran antes a main, esta revisión se renumera para que
siga a la última (el CI controla que haya una sola cabeza).

Pasos de upgrade (cada uno se puede repetir sin romper nada):
1. Crea `positions` y `people.position_id`.
2. Un puesto por persona, con su `role` y `area` de hoy. Las personas de
   data/people.yaml reciben su código (P001…); cualquier otra fila, uno propio
   (`legacy-position-<id>`) para no perder su rol.
3. `manager_key` pasa a `positions.reports_to`: el puesto del jefe.
4. Las claves viejas pasan a legajo (E0001…), solo si el legajo no está tomado.
5. Se borran `role`, `area`, `is_manager` y `manager_key` (los sumó la 0005; ese
   modelo se deja a propósito).
6. Misiones: `helpdesk` pasa a `position` con el puesto de Mesa de Ayuda (P020), en
   `quests` y en `approvals`.

El downgrade vuelve las columnas viejas desde el puesto. Si un puesto tiene más de
una persona, `manager_key` apunta a la más antigua; toda misión `position` vuelve a
ser `helpdesk`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Congelado acá a propósito: data/people.yaml va a seguir cambiando y la migración
# tiene que dar siempre lo mismo. (clave vieja, legajo, puesto)
KEYS: tuple[tuple[str, str, str], ...] = (
    ("ana-ingresante", "E0001", "P001"),
    ("veronica-salgado", "E0002", "P002"),
    ("gerente-general", "E0003", "P003"),
    ("lorena-quiroga", "E0004", "P004"),
    ("martin-beltran", "E0005", "P005"),
    ("ignacio-pereyra", "E0006", "P006"),
    ("rocio-miranda", "E0007", "P007"),
    ("julian-rearte", "E0008", "P008"),
    ("carla-bianchi", "E0009", "P009"),
    ("pablo-dominguez", "E0010", "P010"),
    ("jefe-operaciones", "E0011", "P011"),
    ("sergio-arriaga", "E0012", "P012"),
    ("daniela-foglia", "E0013", "P013"),
    ("gaston-ruiz", "E0014", "P014"),
    ("hernan-ledesma", "E0015", "P015"),
    ("referente-logistica", "E0016", "P016"),
    ("silvina-ortega", "E0017", "P017"),
    ("jefe-compras", "E0018", "P018"),
    ("nahuel-ferreyra", "E0019", "P019"),
    ("referente-sistemas", "E0020", "P020"),
    ("mariana-costas", "E0021", "P021"),
    ("jefa-rrhh", "E0022", "P022"),
    ("alejandro-benitez", "E0023", "P023"),
    ("federico-medina", "E0024", "P024"),
    ("valeria-acosta", "E0025", "P025"),
    ("tomas-gimenez", "E0026", "P026"),
    ("natalia-herrera", "E0027", "P027"),
)
# El puesto que hacía de Mesa de Ayuda (Referente de Mesa de Ayuda y Sistemas)
HELPDESK = ("P020", "Referente de Mesa de Ayuda y Sistemas", "Sistemas")

_MAPPING = "mapping(old_key, legajo, position_key) AS (VALUES {})".format(
    ", ".join(f"('{old}', '{legajo}', '{position}')" for old, legajo, position in KEYS)
)


def _position_key(person: str) -> str:
    # El código del puesto de una persona: el de la tabla, o uno propio si no está
    return f"COALESCE(m.position_key, 'legacy-position-' || {person}.id::text)"


def upgrade() -> None:
    op.create_table(
        "positions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("area", sa.String(length=120), nullable=False),
        sa.Column(
            "reports_to",
            sa.Integer(),
            sa.ForeignKey("positions.id", name="fk_positions_reports_to", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.UniqueConstraint("key", name="uq_positions_key"),
    )
    op.add_column(
        "people",
        sa.Column(
            "position_id",
            sa.Integer(),
            sa.ForeignKey("positions.id", name="fk_people_position_id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    # 2. Un puesto por persona, con su rol y área de hoy
    op.execute(
        f"""
        WITH {_MAPPING}
        INSERT INTO positions (key, title, area)
        SELECT {_position_key("p")}, p.role, p.area
        FROM people p LEFT JOIN mapping m ON m.old_key = p.key
        ON CONFLICT (key) DO NOTHING
        """
    )
    op.execute(
        f"""
        WITH {_MAPPING}
        UPDATE people p SET position_id = pos.id
        FROM people src LEFT JOIN mapping m ON m.old_key = src.key
        JOIN positions pos ON pos.key = {_position_key("src")}
        WHERE src.id = p.id AND p.position_id IS NULL
        """
    )

    # 3. El jefe de cada persona pasa a ser el puesto de arriba
    op.execute(
        """
        UPDATE positions pos SET reports_to = boss.position_id
        FROM people p JOIN people boss ON boss.key = p.manager_key
        WHERE pos.id = p.position_id
          AND boss.id <> p.id
          AND boss.position_id IS NOT NULL
          AND boss.position_id <> pos.id
          AND pos.reports_to IS NULL
        """
    )

    # 4. Claves viejas a legajo
    op.execute(
        f"""
        WITH {_MAPPING}
        UPDATE people p SET key = m.legajo
        FROM mapping m
        WHERE p.key = m.old_key
          AND NOT EXISTS (SELECT 1 FROM people taken WHERE taken.key = m.legajo)
        """
    )

    # 5. Lo que ahora sale del puesto
    for column in ("role", "area", "is_manager", "manager_key"):
        op.drop_column("people", column)

    # 6. Quién aprueba: helpdesk pasa a ser un puesto
    op.add_column(
        "quests",
        sa.Column(
            "approver_position_id",
            sa.Integer(),
            sa.ForeignKey("positions.id", name="fk_quests_approver_position_id"),
            nullable=True,
        ),
    )
    op.drop_constraint("ck_quests_approver", "quests", type_="check")
    op.execute(
        sa.text(
            """
            INSERT INTO positions (key, title, area)
            SELECT :key, :title, :area
            WHERE EXISTS (SELECT 1 FROM quests WHERE approver = 'helpdesk')
            ON CONFLICT (key) DO NOTHING
            """
        ).bindparams(key=HELPDESK[0], title=HELPDESK[1], area=HELPDESK[2])
    )
    op.execute(
        sa.text(
            """
            UPDATE quests SET approver = 'position',
                approver_position_id = (SELECT id FROM positions WHERE key = :key)
            WHERE approver = 'helpdesk'
            """
        ).bindparams(key=HELPDESK[0])
    )
    op.create_check_constraint(
        "ck_quests_approver", "quests", "approver IN ('manager', 'position', 'agent')"
    )
    op.create_check_constraint(
        "ck_quests_approver_position",
        "quests",
        "(approver = 'position') = (approver_position_id IS NOT NULL)",
    )
    op.drop_constraint("ck_approvals_approver_type", "approvals", type_="check")
    op.execute("UPDATE approvals SET approver_type = 'position' WHERE approver_type = 'helpdesk'")
    op.create_check_constraint(
        "ck_approvals_approver_type",
        "approvals",
        "approver_type IN ('manager', 'position', 'agent')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_approvals_approver_type", "approvals", type_="check")
    op.execute("UPDATE approvals SET approver_type = 'helpdesk' WHERE approver_type = 'position'")
    op.create_check_constraint(
        "ck_approvals_approver_type",
        "approvals",
        "approver_type IN ('manager', 'helpdesk', 'agent')",
    )
    op.drop_constraint("ck_quests_approver_position", "quests", type_="check")
    op.drop_constraint("ck_quests_approver", "quests", type_="check")
    op.execute("UPDATE quests SET approver = 'helpdesk' WHERE approver = 'position'")
    op.drop_column("quests", "approver_position_id")
    op.create_check_constraint(
        "ck_quests_approver", "quests", "approver IN ('manager', 'helpdesk', 'agent')"
    )

    op.add_column("people", sa.Column("role", sa.String(length=160), nullable=True))
    op.add_column("people", sa.Column("area", sa.String(length=120), nullable=True))
    op.add_column(
        "people",
        sa.Column("is_manager", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("people", sa.Column("manager_key", sa.String(length=80), nullable=True))
    op.execute(
        """
        UPDATE people p SET role = pos.title, area = pos.area,
            is_manager = EXISTS (SELECT 1 FROM positions sub WHERE sub.reports_to = pos.id)
        FROM positions pos
        WHERE pos.id = p.position_id
        """
    )
    op.execute("UPDATE people SET role = COALESCE(role, ''), area = COALESCE(area, '')")
    op.alter_column("people", "role", existing_type=sa.String(length=160), nullable=False)
    op.alter_column("people", "area", existing_type=sa.String(length=120), nullable=False)

    # Primero las claves viejas, así manager_key queda con ellas
    op.execute(
        f"""
        WITH {_MAPPING}
        UPDATE people p SET key = m.old_key
        FROM mapping m
        WHERE p.key = m.legajo
          AND NOT EXISTS (SELECT 1 FROM people taken WHERE taken.key = m.old_key)
        """
    )
    op.execute(
        """
        UPDATE people p SET manager_key = (
            SELECT boss.key FROM people boss
            WHERE boss.position_id = pos.reports_to AND boss.id <> p.id
            ORDER BY boss.id LIMIT 1
        )
        FROM positions pos
        WHERE pos.id = p.position_id AND pos.reports_to IS NOT NULL
        """
    )
    op.drop_column("people", "position_id")
    op.drop_table("positions")
