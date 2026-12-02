# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Lo que cambia el estado de una misión: el ingresante entrega la evidencia, el
agente revisa las suyas y el jefe decide lo que queda esperando aprobación.

Las usan la pantalla del Empleado y el panel del jefe (y, más adelante, Slack).
Cada decisión queda en `approvals` con quién y cuándo: es la métrica de
horas-persona del TP. Los puntos no se guardan aparte: salen de las misiones
aprobadas (ver `board.employee_board`).
"""

from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.db.session import session_scope
from onboarding.game.models import Approval, Evidence, Person, QuestAssignment, QuestRow
from onboarding.game.people import team_for_manager
from onboarding.game.quests import STATUS_LABELS

Decision = Literal["approved", "rejected"]
# El veredicto del agente (validate_evidence), con los mismos nombres
AgentVerdict = Literal["approved", "needs_review", "incomplete"]
# Se puede entregar lo que todavía no se hizo o lo que el jefe rechazó
CAN_SUBMIT = ("pending", "rejected")
# Lo que antecede al motivo cuando el agente recomienda aprobar (lo lee el jefe)
RECOMMENDS_APPROVAL = "Recomienda aprobarla"


NOT_ALLOWED = "Solo un jefe o quien ocupe el puesto que la aprueba puede decidir esta misión."


class MissionError(ValueError):
    """Lo pedido no se puede hacer. El mensaje es para mostrárselo a la persona."""


def _assignment(
    session: Session, person_key: str, quest_key: str
) -> tuple[QuestAssignment, QuestRow]:
    """La asignación, bloqueada hasta el final de la transacción.

    Con el bloqueo, dos pedidos sobre la misma misión (un doble clic, dos jefes a
    la vez) van de a uno: el segundo espera, lee el estado que dejó el primero y
    sus chequeos lo frenan. Sin él, los dos verían la misión entregada y los dos
    la decidirían.
    """
    row = session.execute(
        select(QuestAssignment, QuestRow)
        .join(Person, QuestAssignment.person_id == Person.id)
        .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
        .where(Person.key == person_key, QuestRow.key == quest_key)
        .with_for_update(of=QuestAssignment)
        # Si la sesión ya tenía la asignación cargada, la pisa con lo que hay en la base
        .execution_options(populate_existing=True)
    ).first()
    if row is None:
        raise MissionError("Esa persona no tiene esa misión asignada.")
    assignment, quest = row
    return assignment, quest


def submit_evidence(
    person_key: str, quest_key: str, text: str, session: Session | None = None
) -> None:
    """Guarda la evidencia y deja la misión esperando aprobación."""
    text = text.strip()
    if not text:
        raise MissionError("Escribí la evidencia antes de entregarla.")
    with session_scope(session, commit=True) as db_session:
        assignment, quest = _assignment(db_session, person_key, quest_key)
        if assignment.status not in CAN_SUBMIT:
            status = STATUS_LABELS[assignment.status].lower()
            raise MissionError(f"«{quest.title}» ya está {status}: no hace falta entregarla.")
        db_session.add(Evidence(assignment_id=assignment.id, text=text))
        assignment.status = "submitted"
        assignment.review_note = None  # la nota era de la entrega anterior
        db_session.flush()


def decide_mission(
    manager_key: str,
    person_key: str,
    quest_key: str,
    decision: Decision,
    session: Session | None = None,
) -> None:
    """Una persona aprueba o rechaza una misión entregada. `manager_key` es quien decide.

    Pueden decidir:
    - un jefe de la línea de reporte del ingresante (según el organigrama de puestos),
      cualquier misión: las suyas, las de un puesto (si está vacante, no se traba) y
      las del agente (con lo que recomendó el agente);
    - quien ocupa hoy el puesto que aprueba una misión `approver: position`.

    En `approvals` queda quién decidió y en qué carácter (`manager` o `position`).
    """
    if decision not in ("approved", "rejected"):
        raise MissionError("La decisión tiene que ser aprobar o rechazar.")
    with session_scope(session, commit=True) as db_session:
        decider = db_session.scalar(select(Person).where(Person.key == manager_key))
        if decider is None:
            raise MissionError(NOT_ALLOWED)
        team = {person.key for person in team_for_manager(manager_key, db_session)}
        assignment, quest = _assignment(db_session, person_key, quest_key)
        by_position = (
            quest.approver == "position"
            and decider.position_id is not None
            and decider.position_id == quest.approver_position_id
        )
        if not by_position and person_key not in team:
            raise MissionError("Esa persona no está en tu equipo." if team else NOT_ALLOWED)
        if assignment.status != "submitted":
            raise MissionError(f"«{quest.title}» no está esperando aprobación.")
        db_session.add(
            Approval(
                assignment_id=assignment.id,
                approved_by=decider.id,
                approver_type="position" if by_position else "manager",
                decision=decision,
            )
        )
        assignment.status = decision
        assignment.completed_at = datetime.now(UTC) if decision == "approved" else None
        # La nota del agente era para el jefe; si queda, el ingresante la vería como
        # "Te falta"
        assignment.review_note = None
        db_session.flush()


def apply_agent_review(
    person_key: str,
    quest_key: str,
    verdict: AgentVerdict,
    note: str = "",
    session: Session | None = None,
) -> None:
    """Guarda lo que dijo el agente sobre una misión entregada de `approver: agent`.

    El agente recomienda y el jefe confirma (docs/arquitectura.md): el agente nunca
    cierra una misión ni suma puntos.

    - aprobada: sigue esperando aprobación, con "Recomienda aprobarla" en la nota;
      el jefe la confirma con un clic.
    - incompleta: queda rechazada, con lo que falta en la nota, para volver a entregar.
    - revisión humana: sigue esperando aprobación, con el motivo; la decide el jefe.
    """
    if verdict not in ("approved", "needs_review", "incomplete"):
        raise MissionError("El veredicto del agente no es válido.")
    with session_scope(session, commit=True) as db_session:
        assignment, quest = _assignment(db_session, person_key, quest_key)
        if quest.approver != "agent":
            raise MissionError(f"«{quest.title}» no la revisa el agente.")
        if assignment.status != "submitted":
            raise MissionError(f"«{quest.title}» no está esperando aprobación.")
        note = note.strip()
        if verdict == "approved":
            note = f"{RECOMMENDS_APPROVAL}: {note}" if note else f"{RECOMMENDS_APPROVAL}."
        assignment.review_note = note or None
        if verdict == "incomplete":
            # Devolverla no da puntos: el agente puede hacerlo solo
            db_session.add(
                Approval(assignment_id=assignment.id, approver_type="agent", decision="rejected")
            )
            assignment.status = "rejected"
            assignment.completed_at = None
        db_session.flush()
