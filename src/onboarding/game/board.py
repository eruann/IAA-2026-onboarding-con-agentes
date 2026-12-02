# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Los tableros: el del ingresante (sus misiones, puntos y nivel) y el del jefe
(las misiones que esperan algo de los ingresantes).

Solo leen. Entregar evidencia y aprobar están en `missions.py`; canjear, en
`rewards.py`.
"""

from dataclasses import dataclass

from sqlalchemy import case, false, func, or_, select
from sqlalchemy.orm import Session

from onboarding.db.session import session_scope
from onboarding.game.models import (
    Evidence,
    Person,
    Position,
    QuestAssignment,
    QuestRow,
    Redemption,
)
from onboarding.game.people import PersonCard, holder_names, person_cards, team_for_manager
from onboarding.game.points import level_for
from onboarding.game.quests import QuestStatus

# Para el ingresante: primero lo que espera algo de él, al final lo ya cerrado
EMPLOYEE_ORDER: dict[str, int] = {"rejected": 0, "pending": 1, "submitted": 2, "approved": 3}
# Para el jefe: primero lo que tiene que mover él (evidencia entregada). Lo aprobado
# o rechazado ya no necesita nada de su parte y no se muestra.
MANAGER_ORDER: dict[str, int] = {"submitted": 0, "pending": 1}
# Con quién hablar se muestra mientras la misión espera algo del ingresante. Lo ya
# entregado queda con la persona con la que habló: eso lo dice su evidencia.
CONTACT_STATUSES = ("pending", "rejected")


@dataclass(frozen=True)
class MissionCard:
    key: str
    title: str
    description: str
    points: int
    status: QuestStatus
    evidence_required: str
    review_note: str | None = None  # lo que dijo el agente (por ejemplo, qué falta)
    approver: str = ""  # quién la aprueba: manager, position o agent
    contact: str | None = None  # con quién hablar: quien ocupa hoy su contact_position


@dataclass(frozen=True)
class EmployeeBoard:
    missions: list[MissionCard]
    earned: int  # puntos de las misiones aprobadas
    spent: int  # puntos ya canjeados

    @property
    def available(self) -> int:
        return self.earned - self.spent

    @property
    def level(self) -> str:
        return level_for(self.earned)


# recorrido: tablero-empleado
def employee_board(person_key: str, session: Session | None = None) -> EmployeeBoard:
    """El tablero de una persona. Si no existe o no tiene misiones, queda vacío."""
    with session_scope(session) as db_session:
        return _board(db_session, person_key)


def _board(session: Session, person_key: str) -> EmployeeBoard:
    person_id = session.scalar(select(Person.id).where(Person.key == person_key))
    if person_id is None:
        return EmployeeBoard(missions=[], earned=0, spent=0)
    rows = session.execute(
        select(QuestRow, QuestAssignment.status, QuestAssignment.review_note)
        .join(QuestAssignment, QuestAssignment.quest_id == QuestRow.id)
        .where(QuestAssignment.person_id == person_id)
    ).all()
    contacts = _contacts(
        session,
        {quest.contact_position_id for quest, status, _ in rows if status in CONTACT_STATUSES},
    )
    missions = sorted(
        (
            MissionCard(
                quest.key,
                quest.title,
                quest.description,
                quest.points,
                status,
                quest.evidence_required,
                review_note,
                quest.approver,
                contacts.get(quest.contact_position_id) if status in CONTACT_STATUSES else None,
            )
            for quest, status, review_note in rows
        ),
        key=lambda mission: (EMPLOYEE_ORDER.get(mission.status, 9), mission.title),
    )
    spent = session.scalar(
        select(func.coalesce(func.sum(Redemption.points_spent), 0)).where(
            Redemption.person_id == person_id
        )
    )
    earned = sum(mission.points for mission in missions if mission.status == "approved")
    return EmployeeBoard(missions=missions, earned=earned, spent=spent)


def _contacts(session: Session, position_ids: set[int | None]) -> dict[int, str]:
    """Cómo se le dice al ingresante con quién hablar, por puesto: quienes lo ocupan
    hoy y el título del puesto, o que está vacante."""
    position_ids.discard(None)
    if not position_ids:
        return {}
    names = holder_names(session, position_ids)
    titles = dict(
        session.execute(
            select(Position.id, Position.title).where(Position.id.in_(position_ids))
        ).all()
    )
    return {
        position_id: (
            f"{' o '.join(names[position_id])} ({title})"
            if position_id in names
            else f"{title} (hoy vacante: preguntale a tu jefe)"
        )
        for position_id, title in titles.items()
    }


@dataclass(frozen=True)
class PendingMission:
    person: str
    quest: str
    status: QuestStatus
    # Para decidir desde el panel: qué misión de quién, quién la aprueba y lo último
    # que entregó el ingresante (None si todavía no entregó nada)
    person_key: str = ""
    quest_key: str = ""
    approver: str = ""
    evidence: str | None = None
    review_note: str | None = None  # por qué el agente pidió que decida una persona


@dataclass(frozen=True)
class ManagerBoard:
    pending: list[PendingMission]
    newcomers: list[PersonCard]


def manager_board(session: Session | None = None, manager_key: str | None = None) -> ManagerBoard:
    """Misiones pendientes e ingresantes; opcionalmente, solo lo que le toca a una
    persona: su equipo (con los reportes indirectos) y las misiones que aprueba su
    puesto. Sin `manager_key`, todo."""
    with session_scope(session) as db_session:
        team_keys = None
        approver_position = None
        if manager_key is not None:
            team_keys = {person.key for person in team_for_manager(manager_key, db_session)}
            approver_position = db_session.scalar(
                select(Person.position_id).where(Person.key == manager_key)
            )
            approves = approver_position is not None and db_session.scalar(
                select(func.count(QuestRow.id)).where(
                    QuestRow.approver_position_id == approver_position
                )
            )
            if not team_keys and not approves:
                return ManagerBoard(pending=[], newcomers=[])

        newcomers_query = select(Person).where(Person.is_newcomer.is_(True))
        if team_keys is not None:
            newcomers_query = newcomers_query.where(Person.key.in_(team_keys))
        newcomers = person_cards(
            db_session, db_session.scalars(newcomers_query.order_by(Person.name)).all()
        )
        # El orden lo hace la base: así respeta acentos y mayúsculas como Postgres
        pending_conditions = [
            Person.is_newcomer.is_(True),
            QuestAssignment.status.in_(MANAGER_ORDER),
        ]
        if team_keys is not None:
            # Lo de su equipo, y lo que aprueba su puesto aunque no sea de su equipo
            by_position = (
                QuestRow.approver_position_id == approver_position
                if approver_position is not None
                else false()
            )
            pending_conditions.append(or_(Person.key.in_(team_keys), by_position))
        latest_evidence = (
            select(Evidence.text)
            .where(Evidence.assignment_id == QuestAssignment.id)
            .order_by(Evidence.submitted_at.desc(), Evidence.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        rows = db_session.execute(
            select(
                Person.name,
                QuestRow.title,
                QuestAssignment.status,
                Person.key,
                QuestRow.key,
                QuestRow.approver,
                latest_evidence,
                QuestAssignment.review_note,
            )
            .join(Person, QuestAssignment.person_id == Person.id)
            .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
            .where(*pending_conditions)
            .order_by(
                case(MANAGER_ORDER, value=QuestAssignment.status), Person.name, QuestRow.title
            )
        ).all()
    pending = [PendingMission(*row) for row in rows]
    return ManagerBoard(pending=pending, newcomers=newcomers)
