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

# Lo que el asistente no guarda, o guarda sin datos de la persona
NOT_STORED = (
    "La conversación del chat: no queda guardada en la base.",
    "Las llamadas al modelo se registran solo con su costo y su duración, sin tu "
    "nombre ni lo que escribiste.",
)
# Lo que el asistente aprende de las conversaciones (agente de Grafo)
# TODO(experiencia + grafo): cuando la red informal se guarde, listar acá lo que
# dice de esta persona ("sabe de…", "le consultan…") en vez de este aviso.
LEARNED = (
    "El asistente puede detectar en las conversaciones quién sabe de qué tema, para "
    "sugerir a quién consultar. Hoy eso no se guarda."
)


@dataclass(frozen=True)
class StoredEvidence:
    quest: str
    text: str
    submitted_at: datetime


@dataclass(frozen=True)
class StoredDecision:
    quest: str
    decision: str  # Aprobada o Rechazada
    by: str  # quién decidió: el nombre del jefe o "El agente"
    decided_at: datetime
    note: str | None  # lo que dijo el agente, si revisó esa misión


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
    redemptions: list[StoredRedemption]


def stored_data(person_key: str, session: Session | None = None) -> StoredData | None:
    """Todo lo que la base guarda de una persona, del más nuevo al más viejo.

    None si la persona no existe.
    """
    with session_scope(session) as db_session:
        person = db_session.scalar(select(Person).where(Person.key == person_key))
        if person is None:
            return None
        manager = db_session.scalar(select(Person).where(Person.key == person.manager_key))
        profile = [
            ("Nombre", person.name),
            ("Rol", person.role),
            ("Área", person.area),
            ("Jefe directo", manager.name if manager else "—"),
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
                DECISION_LABELS.get(decision, decision),
                approver_name or "El agente",
                decided_at,
                note if approver_type == "agent" else None,
            )
            for title, decision, approver_type, approver_name, decided_at, note in (
                db_session.execute(
                    select(
                        QuestRow.title,
                        Approval.decision,
                        Approval.approver_type,
                        approver.name,
                        Approval.decided_at,
                        QuestAssignment.review_note,
                    )
                    .join(QuestAssignment, Approval.assignment_id == QuestAssignment.id)
                    .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
                    .outerjoin(approver, Approval.approved_by == approver.id)
                    .where(QuestAssignment.person_id == person.id)
                    .order_by(Approval.decided_at.desc(), Approval.id.desc())
                )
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
    return StoredData(profile, evidences, decisions, redemptions)
