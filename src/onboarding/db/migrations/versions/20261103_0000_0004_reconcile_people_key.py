"""Reconcilia la clave natural de people con el modelo actual.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Restricción de unicidad de people.key: con nombre propio, como el resto del esquema
UNIQUE_KEY = "uq_people_key"
POSTGRES_DEFAULT_KEY = "people_key_key"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("people")}
    if "key" not in columns:
        op.add_column("people", sa.Column("key", sa.String(length=80), nullable=True))

    # Las filas conocidas conservan las claves de data/people.yaml para que el
    # próximo seed las actualice en vez de crear personas duplicadas. Si un nombre
    # está repetido, la clave va solo a la fila más vieja (y solo si nadie la usa):
    # así la restricción de unicidad de más abajo no falla.
    op.execute(
        sa.text(
            """
            UPDATE people
            SET key = known.key
            FROM (VALUES
                ('Ana Ruiz', 'ana-ingresante'),
                ('Marcela Duarte', 'jefe-operaciones'),
                ('Pablo Sosa', 'referente-logistica'),
                ('Diego Fernández', 'jefe-compras'),
                ('Lucía Paredes', 'referente-sistemas'),
                ('Romina Castro', 'jefa-rrhh'),
                ('Martín Ibarra', 'gerente-general')
            ) AS known(name, key)
            WHERE people.name = known.name
              AND (people.key IS NULL OR people.key = '')
              AND people.id = (
                  SELECT min(other.id) FROM people AS other
                  WHERE other.name = known.name
                    AND (other.key IS NULL OR other.key = '')
              )
              AND NOT EXISTS (SELECT 1 FROM people AS taken WHERE taken.key = known.key)
            """
        )
    )
    # El resto (personas que no están en el yaml o nombres repetidos) queda con
    # una clave única derivada del id.
    op.execute(
        sa.text(
            """
            UPDATE people
            SET key = 'legacy-person-' || id::text
            WHERE key IS NULL OR key = ''
            """
        )
    )
    op.alter_column("people", "key", existing_type=sa.String(length=80), nullable=False)

    # Mismo nombre en todas las bases: en las creadas por 0003 Postgres le puso
    # `people_key_key` (por el unique=True de la columna); acá se renombra.
    key_constraints = [
        constraint["name"]
        for constraint in inspector.get_unique_constraints("people")
        if constraint["column_names"] == ["key"]
    ]
    if not key_constraints:
        op.create_unique_constraint(UNIQUE_KEY, "people", ["key"])
    elif UNIQUE_KEY not in key_constraints:
        op.execute(f'ALTER TABLE people RENAME CONSTRAINT "{key_constraints[0]}" TO {UNIQUE_KEY}')


def downgrade() -> None:
    # La columna `key` es parte del esquema de 0003, así que se queda. Solo vuelve
    # el nombre que Postgres le da a la restricción en 0003.
    op.execute(f"ALTER TABLE people RENAME CONSTRAINT {UNIQUE_KEY} TO {POSTGRES_DEFAULT_KEY}")
