# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Panel del jefe: ver progreso y validar misiones. Titular: rol Experiencia."""

from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from onboarding.db.session import get_session
from onboarding.game import STATUS_LABELS, Decision, MissionError, decide_mission, manager_board

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(tags=["panel"])
DbSession = Annotated[Session, Depends(get_session)]

# Quién decide las misiones que el jefe no aprueba desde el panel
APPROVER_LABELS = {"helpdesk": "La aprueba Mesa de Ayuda", "agent": "La revisa el agente"}
DONE_MESSAGES = {"approved": "Aprobaste «{quest}».", "rejected": "Rechazaste «{quest}»."}


@router.get("/panel", response_class=HTMLResponse)
# recorrido: panel-jefe
def panel_home(
    request: Request,
    session: DbSession,
    manager_key: str | None = None,
    notice: str | None = None,
) -> HTMLResponse:
    # Primero lo que el jefe tiene que mover (evidencia entregada), después lo que
    # el ingresante todavía no hizo (ver game.manager_board)
    board = manager_board(session, manager_key=manager_key)
    for_team = manager_key is not None
    pending = [
        {
            "person": item.person,
            "quest": item.quest,
            "status": STATUS_LABELS[item.status],
            "evidence": item.evidence,
            "person_key": item.person_key,
            "quest_key": item.quest_key,
            # Los botones, solo para el jefe y en lo que le toca decidir a él
            "can_decide": for_team and item.status == "submitted" and item.approver == "manager",
            "decided_by": APPROVER_LABELS.get(item.approver, ""),
        }
        for item in board.pending
    ]
    return templates.TemplateResponse(
        request=request,
        name="panel/index.html",
        # Con jefe, la lista vacía es "tu equipo no tiene ingresantes", no "falta el seed"
        context={
            "pending": pending,
            "people": board.newcomers,
            "for_team": for_team,
            "manager_key": manager_key,
            "notice": notice,
        },
    )


@router.post("/panel/decision")
def panel_decision(
    session: DbSession,
    manager_key: Annotated[str, Form()],
    person_key: Annotated[str, Form()],
    quest_key: Annotated[str, Form()],
    quest: Annotated[str, Form()],
    decision: Annotated[Decision, Form()],
) -> RedirectResponse:
    """El clic de Aprobar o Rechazar. Vuelve al panel con un aviso de cómo salió."""
    try:
        decide_mission(manager_key, person_key, quest_key, decision, session)
        session.commit()
        notice = DONE_MESSAGES[decision].format(quest=quest)
    except MissionError as error:
        # decide_mission controla todo antes de escribir: no hay nada que deshacer
        notice = str(error)
    query = urlencode({"manager_key": manager_key, "notice": notice})
    # 303: el navegador vuelve al panel con GET, y recargar no repite la decisión
    return RedirectResponse(f"/panel?{query}", status_code=303)
