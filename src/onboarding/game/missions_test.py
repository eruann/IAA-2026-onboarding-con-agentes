import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.game.board import employee_board
from onboarding.game.missions import MissionError, decide_mission, submit_evidence
from onboarding.game.models import Approval, Evidence, Person, QuestAssignment, QuestRow


def _person(key: str, **fields) -> Person:
    defaults = {"name": key, "role": "Rol", "area": "X", "is_newcomer": False}
    return Person(key=key, **(defaults | fields))


def _quest(key: str, approver: str = "manager", points: int = 40) -> QuestRow:
    return QuestRow(
        key=key,
        title=f"Misión {key}",
        description="Descripción",
        points=points,
        approver=approver,
        evidence_required="Contá qué hiciste.",
    )


@pytest.fixture
def team(db_session: Session) -> dict:
    """Gerente → jefa → ingresante, y una jefa de otra área."""
    people = {
        "gerente": _person("m-gerente", is_manager=True),
        "jefa": _person("m-jefa", is_manager=True, manager_key="m-gerente"),
        "ingresante": _person("m-ana", is_newcomer=True, manager_key="m-jefa"),
        "otra_jefa": _person("m-otra-jefa", is_manager=True),
        "colega": _person("m-colega", manager_key="m-jefa"),
    }
    quests = {
        "jefe": _quest("m-jefe"),
        "mesa": _quest("m-mesa", approver="helpdesk"),
    }
    db_session.add_all([*people.values(), *quests.values()])
    db_session.flush()
    assignments = {
        name: QuestAssignment(person_id=people["ingresante"].id, quest_id=quest.id)
        for name, quest in quests.items()
    }
    db_session.add_all(assignments.values())
    db_session.flush()
    return {"people": people, "quests": quests, "assignments": assignments}


@pytest.mark.db
def test_entregar_guarda_la_evidencia_y_espera_aprobacion(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-jefe", "  Almorcé con Pablo.  ", db_session)

    assignment = team["assignments"]["jefe"]
    evidence = db_session.scalar(select(Evidence).where(Evidence.assignment_id == assignment.id))
    assert assignment.status == "submitted"
    assert evidence.text == "Almorcé con Pablo."


@pytest.mark.db
def test_no_se_entrega_vacia_ni_dos_veces(db_session: Session, team) -> None:
    with pytest.raises(MissionError, match="Escribí la evidencia"):
        submit_evidence("m-ana", "m-jefe", "   ", db_session)

    submit_evidence("m-ana", "m-jefe", "Listo.", db_session)
    with pytest.raises(MissionError, match="ya está esperando aprobación"):
        submit_evidence("m-ana", "m-jefe", "Otra vez.", db_session)


@pytest.mark.db
def test_no_se_entrega_una_mision_que_no_tiene(db_session: Session, team) -> None:
    with pytest.raises(MissionError, match="no tiene esa misión"):
        submit_evidence("m-colega", "m-jefe", "Listo.", db_session)


@pytest.mark.db
def test_el_jefe_aprueba_registra_quien_y_suma_los_puntos(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-jefe", "Listo.", db_session)

    decide_mission("m-jefa", "m-ana", "m-jefe", "approved", db_session)

    assignment = team["assignments"]["jefe"]
    approval = db_session.scalar(select(Approval).where(Approval.assignment_id == assignment.id))
    assert assignment.status == "approved" and assignment.completed_at is not None
    assert (approval.approved_by, approval.approver_type, approval.decision) == (
        team["people"]["jefa"].id,
        "manager",
        "approved",
    )
    assert employee_board("m-ana", db_session).earned == 40


@pytest.mark.db
def test_un_jefe_de_mas_arriba_tambien_puede_decidir(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-jefe", "Listo.", db_session)

    decide_mission("m-gerente", "m-ana", "m-jefe", "approved", db_session)

    assert team["assignments"]["jefe"].status == "approved"


@pytest.mark.db
def test_rechazada_se_puede_volver_a_entregar(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-jefe", "Listo.", db_session)
    decide_mission("m-jefa", "m-ana", "m-jefe", "rejected", db_session)

    assignment = team["assignments"]["jefe"]
    assert assignment.status == "rejected" and assignment.completed_at is None
    submit_evidence("m-ana", "m-jefe", "Ahora con lo que faltaba.", db_session)
    assert assignment.status == "submitted"


@pytest.mark.db
@pytest.mark.parametrize(
    ("manager_key", "message"),
    [
        ("m-otra-jefa", "no está en tu equipo"),
        ("m-colega", "Solo un jefe"),
        ("no-existe", "Solo un jefe"),
    ],
)
def test_solo_decide_un_jefe_de_su_linea(
    db_session: Session, team, manager_key: str, message: str
) -> None:
    submit_evidence("m-ana", "m-jefe", "Listo.", db_session)

    with pytest.raises(MissionError, match=message):
        decide_mission(manager_key, "m-ana", "m-jefe", "approved", db_session)
    assert team["assignments"]["jefe"].status == "submitted"


@pytest.mark.db
def test_el_jefe_no_decide_lo_que_aprueba_otro(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-mesa", "Mandé el primer mail.", db_session)

    with pytest.raises(MissionError, match="la aprueba Mesa de Ayuda"):
        decide_mission("m-jefa", "m-ana", "m-mesa", "approved", db_session)


@pytest.mark.db
def test_no_se_decide_lo_que_no_se_entrego(db_session: Session, team) -> None:
    with pytest.raises(MissionError, match="no está esperando aprobación"):
        decide_mission("m-jefa", "m-ana", "m-jefe", "approved", db_session)
    assignment_id = team["assignments"]["jefe"].id
    assert (
        db_session.scalar(select(Approval).where(Approval.assignment_id == assignment_id)) is None
    )


def test_la_decision_tiene_que_ser_aprobar_o_rechazar() -> None:
    with pytest.raises(MissionError, match="aprobar o rechazar"):
        decide_mission("m-jefa", "m-ana", "m-jefe", "quizás")  # type: ignore[arg-type]
