# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Transparencia: qué guarda el asistente sobre una persona.

Lo usa la ventana "Qué guarda el asistente sobre vos" de la pantalla del
Empleado. Solo lee, y solo muestra lo que de verdad está en la base: si algo
cambia en lo que se guarda, esta lista tiene que cambiar con eso.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from onboarding.db.session import session_scope
from onboarding.game.models import (
    Approval,
    Evidence,
    Person,
    QuestAssignment,
    QuestRow,
    Redemption,
)
from onboarding.game.rewards import list_rewards

DECISION_LABELS = {"approved": "Aprobada", "rejected": "Rechazada"}
# El agente nunca aprueba ni rechaza: solo devuelve una entrega incompleta
AGENT_DECISION_LABELS = {"rejected": "Incompleta"}

# Lo que el asistente no guarda, o guarda sin datos de la persona
NOT_STORED = (
    "La conversación del chat: no queda guardada en la base.",
    "Lo que escribís en el chat y en tus evidencias se manda al proveedor del modelo "
    "que configuró la empresa, para que pueda responderte o revisarla. Ese proveedor "
    "tiene su propia política sobre qué guarda.",
    "Cada llamada al modelo deja una línea en el registro del servidor con el modelo, "
    "los tokens y la demora, sin tu nombre ni lo que escribiste.",
)
# Lo que el asistente aprende de las conversaciones (agente de Grafo). El chat del
# Empleado hoy va a answer_question y no pasa por extract_knowledge.
# TODO(experiencia + grafo): si el chat del Empleado alimenta la red informal,
# listar acá lo que dice de esta persona ("sabe de…", "le consultan…"), con una
# consulta de onboarding.knowledge, en vez de este aviso.
LEARNED = (
    "El asistente puede detectar en las conversaciones quién sabe de qué tema, para "
    "sugerir a quién consultar. Lo que escribís en este chat hoy no se usa para eso."
)


@dataclass(frozen=True)
class StoredEvidence:
    quest: str
    text: str
    submitted_at: datetime


@dataclass(frozen=True)
class StoredDecision:
    quest: str
    decision: str  # Aprobada o Rechazada (del jefe) o Incompleta (del agente)
    by: str  # quién decidió: el nombre del jefe o "El agente"
    decided_at: datetime


@dataclass(frozen=True)
class StoredNote:
    """Lo que dijo el agente sobre la última entrega de una misión. Se guarda una
    sola nota por misión: se borra al volver a entregar y cuando decide el jefe."""

    quest: str
    note: str


@dataclass(frozen=True)
class StoredRedemption:
    reward: str
    points: int
    created_at: datetime


@dataclass(frozen=True)
class StoredData:
    profile: list[tuple[str, str]]  # (dato, valor)
    evidences: list[StoredEvidence]
    decisions: list[StoredDecision]
    agent_notes: list[StoredNote]
    redemptions: list[StoredRedemption]


def stored_data(person_key: str, session: Session | None = None) -> StoredData | None:
    """Todo lo que la base guarda de una persona, del más nuevo al más viejo.

    None si la persona no existe.
    """
    with session_scope(session) as db_session:
        person = db_session.scalar(select(Person).where(Person.key == person_key))
        if person is None:
            return None
        position = person.position
        bosses = []
        if position is not None and position.reports_to is not None:
            bosses = db_session.scalars(
                select(Person.name)
                .where(Person.position_id == position.reports_to)
                .order_by(Person.name)
            ).all()
        profile = [
            ("Legajo", person.key),
            ("Nombre", person.name),
            ("Puesto", position.title if position else "—"),
            ("Área", position.area if position else "—"),
            ("Jefe directo", ", ".join(bosses) or "—"),
            ("Ingresante", "Sí" if person.is_newcomer else "No"),
        ]

        evidences = [
            StoredEvidence(title, text or "", submitted_at)
            for title, text, submitted_at in db_session.execute(
                select(QuestRow.title, Evidence.text, Evidence.submitted_at)
                .join(QuestAssignment, Evidence.assignment_id == QuestAssignment.id)
                .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
                .where(QuestAssignment.person_id == person.id)
                .order_by(Evidence.submitted_at.desc(), Evidence.id.desc())
            )
        ]

        approver = aliased(Person)
        decisions = [
            StoredDecision(
                title,
                (AGENT_DECISION_LABELS if approver_type == "agent" else DECISION_LABELS).get(
                    decision, decision
                ),
                approver_name or "El agente",
                decided_at,
            )
            for title, decision, approver_type, approver_name, decided_at in (
                db_session.execute(
                    select(
                        QuestRow.title,
                        Approval.decision,
                        Approval.approver_type,
                        approver.name,
                        Approval.decided_at,
                    )
                    .join(QuestAssignment, Approval.assignment_id == QuestAssignment.id)
                    .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
                    .outerjoin(approver, Approval.approved_by == approver.id)
                    .where(QuestAssignment.person_id == person.id)
                    .order_by(Approval.decided_at.desc(), Approval.id.desc())
                )
            )
        ]

        agent_notes = [
            StoredNote(title, note)
            for title, note in db_session.execute(
                select(QuestRow.title, QuestAssignment.review_note)
                .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
                .where(
                    QuestAssignment.person_id == person.id,
                    QuestAssignment.review_note.is_not(None),
                )
                .order_by(QuestAssignment.id)
            )
        ]

        rows = db_session.execute(
            select(Redemption.reward_key, Redemption.points_spent, Redemption.created_at)
            .where(Redemption.person_id == person.id)
            .order_by(Redemption.created_at.desc(), Redemption.id.desc())
        ).all()
    titles = {reward.get("key"): reward.get("title") for reward in list_rewards()}
    redemptions = [
        StoredRedemption(titles.get(key) or key, points, created_at)
        for key, points, created_at in rows
    ]
    return StoredData(profile, evidences, decisions, agent_notes, redemptions)
