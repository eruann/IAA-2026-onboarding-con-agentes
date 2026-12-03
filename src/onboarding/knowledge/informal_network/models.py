# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

# recorrido: tablas-grafo
"""Tablas de la red informal. Titular: rol Grafo cultural y datos.

El grafo entra en dos tablas (decisión del docx: nada de Neo4j en este alcance):

    nodes(id, type, name, attributes, position)
        id: sale del nombre, salvo un homónimo de una persona (otro id, mismo
            nombre: diego-fernandez-banco-macro); el nombre de una persona puede
            cambiar a uno más completo y el id no. Texto sin largo fijo: el
            nombre de un tema lo escribe el modelo y puede ser largo
        type: person | area | topic | process | conflict
        attributes: de una persona, puesto (position) y empresa (organization)
            si la conversación los dijo; de un conflicto, las relaciones que
            chocan (edges) y sus frases (evidence); de un tema o un proceso, la
            herramienta con que se hace (tool, tool_evidence)
        position: el orden en que el nodo entró al grafo (las aristas lo tienen
            en su id)
    edges(id, source_id, relation, target_id, evidence, criticality, status,
          exclusive, inferred, review_note, weight, confidence, history, created_at)
        relation: knows_about | introduced | belongs_to | owns_process | works_with
            | contradicts (de un conflicto a cada relación que choca)
            | may_be_same (dos personas que pueden ser la misma, para validar)
        criticality: high | medium | low (impacto si se pierde ese conocimiento);
            vacía en may_be_same y contradicts
        status: 0 pendiente | 1 confirmada | 2 rechazada
        exclusive: la frase dice que el sujeto es el único
        inferred: deducida, no dicha (la herramienta de algo que la persona hizo)
        review_note: por qué conviene revisarla (no encaja con el puesto, deducida…)
        weight: de may_be_same, el score de similitud (confidence: la del modelo)
        history: cambios de estado, cada uno con la frase que lo provocó

store.py lee y guarda el grafo en estas tablas (ADR 0015): el código trabaja con el
grafo entero como diccionario, con los mismos campos que el JSON de antes (`source`
y `target` son `source_id` y `target_id`).

`evidence` guarda la frase textual que originó la relación: sin eso no se puede
auditar lo que el agente afirma, ni mostrarle al ingresante de dónde salió.
"""

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from onboarding.db.base import Base

NODE_TYPES = ("person", "area", "topic", "process", "conflict")
RELATIONS = (
    "knows_about",
    "introduced",
    "belongs_to",
    "owns_process",
    "works_with",
    "contradicts",
    "may_be_same",
)
CRITICALITIES = ("high", "medium", "low")
STATUSES = (0, 1, 2)  # pendiente, confirmada, rechazada


def _among(column: str, values: tuple) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class GraphNode(Base):
    __tablename__ = "nodes"
    __table_args__ = (CheckConstraint(_among("type", NODE_TYPES), name="ck_nodes_type"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    attributes: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    position: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )


class GraphEdge(Base):
    __tablename__ = "edges"
    __table_args__ = (
        CheckConstraint(_among("relation", RELATIONS), name="ck_edges_relation"),
        CheckConstraint(
            f"criticality IS NULL OR {_among('criticality', CRITICALITIES)}",
            name="ck_edges_criticality",
        ),
        CheckConstraint(_among("status", STATUSES), name="ck_edges_status"),
        # Para buscar en SQL si una relación ya está (y la inversa, en las simétricas):
        # hoy store.py lo resuelve en memoria; lo usa el paso siguiente del ADR 0015
        Index("ix_edges_source_relation_target", "source_id", "relation", "target_id"),
        Index("ix_edges_target_id", "target_id"),
    )

    # Lo pone store.py (el más alto + 1), igual que en el JSON: la base no lo numera
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    # Si se borra un nodo (se unificó con otro, o se cerró un conflicto), sus
    # relaciones se van con él
    source_id: Mapped[str] = mapped_column(
        Text, ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    relation: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[str] = mapped_column(
        Text, ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    criticality: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default=text("0")
    )
    exclusive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    inferred: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    review_note: Mapped[str | None] = mapped_column(Text)
    weight: Mapped[float | None] = mapped_column(Float)
    confidence: Mapped[float | None] = mapped_column(Float)
    history: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )
