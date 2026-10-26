# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Panel del jefe: ver progreso y validar misiones. Titular: rol Experiencia."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.db.session import get_session
from onboarding.game import STATUS_LABELS, manager_board
from onboarding.game.models import Evidence, Person, QuestAssignment, QuestRow

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(tags=["panel"])
DbSession = Annotated[Session, Depends(get_session)]


@router.get("/panel", response_class=HTMLResponse)
# recorrido: panel-jefe
def panel_home(request: Request, session: DbSession) -> HTMLResponse:
    # Primero lo que el jefe tiene que mover, después lo que el ingresante todavía no hizo.
    board = manager_board(session)
    latest_evidence = (
        select(Evidence.text)
        .where(Evidence.assignment_id == QuestAssignment.id)
        .order_by(Evidence.submitted_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    evidence_rows = session.execute(
        select(Person.name, QuestRow.title, latest_evidence)
        .join(QuestAssignment, QuestAssignment.person_id == Person.id)
        .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
        .where(
            Person.is_newcomer.is_(True),
            QuestAssignment.status.in_(["pending", "submitted"]),
        )
    ).all()
    evidence_by_mission = {
        (person_name, quest_title): evidence
        for person_name, quest_title, evidence in evidence_rows
    }
    pending = [
        {
            "person": item.person,
            "quest": item.quest,
            "status": STATUS_LABELS[item.status],
            "evidence": evidence_by_mission.get((item.person, item.quest)),
        }
        for item in board.pending
    ]
    return templates.TemplateResponse(
        request=request,
        name="panel/index.html",
        context={"pending": pending, "people": board.newcomers},
    )
