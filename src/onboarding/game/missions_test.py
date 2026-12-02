import threading
import time
from uuid import uuid4

import pytest
from sqlalchemy import Engine, create_engine, delete, select, text
from sqlalchemy.orm import Session

from onboarding.game.board import employee_board
from onboarding.game.missions import (
    MissionError,
    apply_agent_review,
    decide_mission,
    submit_evidence,
)
from onboarding.game.models import (
    Approval,
    Evidence,
    Person,
    Position,
    QuestAssignment,
    QuestRow,
)


def _quest(
    key: str, approver: str = "manager", points: int = 40, position_id: int | None = None
) -> QuestRow:
    return QuestRow(
        key=key,
        title=f"Misión {key}",
        description="Descripción",
        points=points,
        approver=approver,
        approver_position_id=position_id,
        evidence_required="Contá qué hiciste.",
    )


@pytest.fixture
def team(db_session: Session, add_person) -> dict:
    """Gerente → jefa → ingresante (y un colega), una jefa de otra área y la referente
    de Mesa de Ayuda, que aprueba la misión de la casilla por su puesto."""
    gerente = add_person("m-gerente")
    jefa = add_person("m-jefa", boss=gerente)
    otra_jefa = add_person("m-otra-jefa")
    people = {
        "gerente": gerente,
        "jefa": jefa,
        "ingresante": add_person("m-ana", boss=jefa, newcomer=True),
        "colega": add_person("m-colega", boss=jefa),
        "otra_jefa": otra_jefa,
        "otro": add_person("m-otro", boss=otra_jefa),
        "mesa": add_person("m-mesa-ref"),
    }
    quests = {
        "jefe": _quest("m-jefe"),
        "mesa": _quest("m-mesa", approver="position", position_id=people["mesa"].position_id),
        "agente": _quest("m-agente", approver="agent"),
    }
    db_session.add_all(quests.values())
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
def test_quien_ocupa_el_puesto_decide_la_mision_de_su_puesto(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-mesa", "Mandé el primer mail.", db_session)

    decide_mission("m-mesa-ref", "m-ana", "m-mesa", "approved", db_session)

    assignment = team["assignments"]["mesa"]
    approval = db_session.scalar(select(Approval).where(Approval.assignment_id == assignment.id))
    assert assignment.status == "approved"
    assert (approval.approver_type, approval.approved_by) == ("position", team["people"]["mesa"].id)


@pytest.mark.db
def test_el_puesto_aprobador_no_decide_otras_misiones(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-jefe", "Listo.", db_session)

    with pytest.raises(MissionError, match="Solo un jefe o quien ocupe el puesto"):
        decide_mission("m-mesa-ref", "m-ana", "m-jefe", "approved", db_session)


@pytest.mark.db
def test_quien_entra_al_puesto_de_la_jefa_decide_por_ella(
    db_session: Session, team, add_person
) -> None:
    add_person("m-reemplazo", position=team["people"]["jefa"].position)
    submit_evidence("m-ana", "m-jefe", "Listo.", db_session)

    decide_mission("m-reemplazo", "m-ana", "m-jefe", "approved", db_session)

    assert team["assignments"]["jefe"].status == "approved"


@pytest.mark.db
def test_el_jefe_tambien_decide_las_de_mesa_de_ayuda(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-mesa", "Mandé el primer mail.", db_session)

    decide_mission("m-jefa", "m-ana", "m-mesa", "approved", db_session)

    assignment = team["assignments"]["mesa"]
    approval = db_session.scalar(select(Approval).where(Approval.assignment_id == assignment.id))
    assert assignment.status == "approved" and approval.approver_type == "manager"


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


def _wait_until_someone_waits_for_a_lock(engine: Engine, seconds: float = 5) -> None:
    """Espera a que alguna conexión de esta base quede frenada esperando un bloqueo."""
    query = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    deadline = time.monotonic() + seconds
    with engine.connect() as connection:
        while time.monotonic() < deadline:
            if connection.execute(query).scalar():
                return
            time.sleep(0.05)
    pytest.fail("El segundo pedido nunca quedó esperando: no hubo carrera que probar.")


@pytest.mark.db
def test_dos_decisiones_a_la_vez_sobre_la_misma_mision_quedan_en_una(database_url: str) -> None:
    """Un doble clic o dos jefes a la vez: decide el primero y el segundo se entera.

    El bloqueo solo se ve entre dos conexiones, así que este test no usa `db_session`
    (que nunca confirma): guarda sus datos de verdad, con claves propias, y los borra
    al terminar.
    """
    engine = create_engine(database_url)
    suffix = uuid4().hex[:8]
    manager_key, person_key, quest_key = (
        f"t-race-{name}-{suffix}" for name in ("jefa", "ana", "q")
    )
    with Session(engine) as setup, setup.begin():
        boss_position = Position(key=f"{manager_key}-pos", title="Jefa", area="X")
        setup.add(boss_position)
        setup.flush()
        position = Position(
            key=f"{person_key}-pos", title="Analista", area="X", reports_to=boss_position.id
        )
        manager = Person(key=manager_key, name="Jefa", position=boss_position)
        newcomer = Person(key=person_key, name="Ana", is_newcomer=True, position=position)
        quest = _quest(quest_key)
        setup.add_all([position, manager, newcomer, quest])
        setup.flush()
        position_ids = [boss_position.id, position.id]
        assignment = QuestAssignment(person_id=newcomer.id, quest_id=quest.id, status="submitted")
        setup.add(assignment)
        setup.flush()
        people_ids, quest_id, assignment_id = [manager.id, newcomer.id], quest.id, assignment.id

    first = Session(engine)
    outcome: dict[str, str] = {}

    def second_click() -> None:
        with Session(engine) as session:
            try:
                decide_mission(manager_key, person_key, quest_key, "rejected", session)
                session.commit()
                outcome["second"] = "decidió"
            except MissionError as error:
                outcome["second"] = str(error)

    try:
        # El primero decide y todavía no confirma: tiene la misión tomada
        decide_mission(manager_key, person_key, quest_key, "approved", first)
        thread = threading.Thread(target=second_click)
        thread.start()
        _wait_until_someone_waits_for_a_lock(engine)
        first.commit()
        thread.join(timeout=10)

        assert "no está esperando aprobación" in outcome.get("second", "")
        with Session(engine) as check:
            decisions = check.scalars(
                select(Approval.decision).where(Approval.assignment_id == assignment_id)
            ).all()
            assert decisions == ["approved"]
            assert check.get(QuestAssignment, assignment_id).status == "approved"
    finally:
        first.close()
        with engine.begin() as cleanup:
            cleanup.execute(delete(Approval).where(Approval.assignment_id == assignment_id))
            cleanup.execute(delete(QuestAssignment).where(QuestAssignment.id == assignment_id))
            cleanup.execute(delete(QuestRow).where(QuestRow.id == quest_id))
            cleanup.execute(delete(Person).where(Person.id.in_(people_ids)))
            cleanup.execute(delete(Position).where(Position.id.in_(position_ids)))
        engine.dispose()


@pytest.mark.db
def test_si_el_agente_aprueba_solo_recomienda_y_confirma_el_jefe(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-agente", "Dos prácticas y el canal.", db_session)

    apply_agent_review("m-ana", "m-agente", "approved", "Trae lo pedido.", db_session)

    # El agente no cierra la misión ni suma puntos: queda para el jefe, con su motivo
    assignment = team["assignments"]["agente"]
    approvals = db_session.scalars(
        select(Approval).where(Approval.assignment_id == assignment.id)
    ).all()
    assert (assignment.status, assignment.review_note) == (
        "submitted",
        "Recomienda aprobarla: Trae lo pedido.",
    )
    assert approvals == [] and employee_board("m-ana", db_session).earned == 0

    decide_mission("m-jefa", "m-ana", "m-agente", "approved", db_session)

    approval = db_session.scalar(select(Approval).where(Approval.assignment_id == assignment.id))
    assert assignment.status == "approved" and approval.approver_type == "manager"
    assert employee_board("m-ana", db_session).earned == 40


@pytest.mark.db
def test_incompleta_vuelve_al_ingresante_con_lo_que_falta(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-agente", "Leí la guía.", db_session)

    apply_agent_review("m-ana", "m-agente", "incomplete", "Contá dos prácticas.", db_session)

    [card] = [m for m in employee_board("m-ana", db_session).missions if m.key == "m-agente"]
    assert (card.status, card.review_note, card.approver) == (
        "rejected",
        "Contá dos prácticas.",
        "agent",
    )
    # Al volver a entregar, la nota vieja ya no corresponde
    submit_evidence("m-ana", "m-agente", "Ahora con las dos prácticas.", db_session)
    assert team["assignments"]["agente"].review_note is None


@pytest.mark.db
def test_revision_humana_queda_para_el_jefe_con_el_motivo(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-agente", "Hice algo.", db_session)

    apply_agent_review("m-ana", "m-agente", "needs_review", "No alcanza para decidir.", db_session)

    assignment = team["assignments"]["agente"]
    assert (assignment.status, assignment.review_note) == ("submitted", "No alcanza para decidir.")
    decide_mission("m-jefa", "m-ana", "m-agente", "approved", db_session)
    assert assignment.status == "approved"


@pytest.mark.db
def test_si_el_jefe_rechaza_no_queda_la_nota_del_agente(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-agente", "Hice algo.", db_session)
    apply_agent_review("m-ana", "m-agente", "needs_review", "No alcanza para decidir.", db_session)

    decide_mission("m-jefa", "m-ana", "m-agente", "rejected", db_session)

    # La nota era para el jefe: el ingresante no la tiene que ver como "Te falta"
    [card] = [m for m in employee_board("m-ana", db_session).missions if m.key == "m-agente"]
    assert (card.status, card.review_note) == ("rejected", None)


@pytest.mark.db
def test_el_agente_solo_revisa_sus_misiones_entregadas(db_session: Session, team) -> None:
    submit_evidence("m-ana", "m-jefe", "Listo.", db_session)
    with pytest.raises(MissionError, match="no la revisa el agente"):
        apply_agent_review("m-ana", "m-jefe", "approved", session=db_session)

    with pytest.raises(MissionError, match="no está esperando aprobación"):
        apply_agent_review("m-ana", "m-agente", "approved", session=db_session)


def test_el_veredicto_del_agente_tiene_que_ser_valido() -> None:
    with pytest.raises(MissionError, match="no es válido"):
        apply_agent_review("m-ana", "m-agente", "quizás")  # type: ignore[arg-type]
