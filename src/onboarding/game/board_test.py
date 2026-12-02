import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.game.board import employee_board, manager_board
from onboarding.game.models import (
    Evidence,
    Person,
    Position,
    QuestAssignment,
    QuestRow,
    Redemption,
)


def _quest(key: str, points: int) -> QuestRow:
    return QuestRow(
        key=key,
        title=f"Misión {key}",
        description="Algo",
        points=points,
        approver="manager",
        evidence_required="Una prueba",
    )


@pytest.mark.db
def test_el_tablero_suma_las_aprobadas_y_descuenta_lo_canjeado(
    db_session: Session, add_person
) -> None:
    person = add_person("t-ana", name="Ana", newcomer=True)
    quests = [_quest("t-a", 60), _quest("t-b", 50), _quest("t-c", 30)]
    db_session.add_all(quests)
    db_session.flush()
    for quest, status in zip(quests, ("approved", "approved", "pending"), strict=True):
        db_session.add(QuestAssignment(person_id=person.id, quest_id=quest.id, status=status))
    db_session.add(Redemption(person_id=person.id, reward_key="cafe", points_spent=50))
    db_session.flush()

    board = employee_board("t-ana", db_session)

    assert (board.earned, board.spent, board.available) == (110, 50, 60)
    assert board.level == "En marcha"
    # Lo pendiente primero, lo aprobado al final
    assert [mission.status for mission in board.missions] == ["pending", "approved", "approved"]


@pytest.mark.db
def test_una_persona_sin_misiones_tiene_el_tablero_vacio(db_session: Session) -> None:
    board = employee_board("no-existe", db_session)

    assert (board.missions, board.earned, board.available, board.level) == (
        [],
        0,
        0,
        "Recién llegado",
    )


@pytest.mark.db
def test_el_tablero_filtra_ingresantes_y_misiones_por_jefe(db_session: Session, add_person) -> None:
    manager_a = add_person("t-manager-a", name="Jefa A")
    manager_b = add_person("t-manager-b", name="Jefe B")
    newcomers = [
        add_person("t-new-a1", name="Ingresante A1", boss=manager_a, newcomer=True),
        add_person("t-new-a2", name="Ingresante A2", boss=manager_a, newcomer=True),
        add_person("t-new-b1", name="Ingresante B1", boss=manager_b, newcomer=True),
    ]
    add_person("t-new-unmanaged", name="Ingresante sin equipo", newcomer=True)
    quests = [_quest("t-team-mission-a", 10), _quest("t-team-mission-b", 20)]
    db_session.add_all(quests)
    db_session.flush()
    db_session.add_all(
        [
            QuestAssignment(
                person_id=person.id, quest_id=quests[index % len(quests)].id, status="submitted"
            )
            for index, person in enumerate(newcomers)
        ]
    )
    db_session.flush()

    board_a = manager_board(db_session, manager_key="t-manager-a")
    board_b = manager_board(db_session, manager_key="t-manager-b")
    board_invalid = manager_board(db_session, manager_key="t-new-unmanaged")

    assert {person.key for person in board_a.newcomers} == {"t-new-a1", "t-new-a2"}
    assert [item.person for item in board_a.pending] == ["Ingresante A1", "Ingresante A2"]
    assert {person.key for person in board_b.newcomers} == {"t-new-b1"}
    assert [item.person for item in board_b.pending] == ["Ingresante B1"]
    assert board_invalid.newcomers == [] and board_invalid.pending == []


@pytest.mark.db
def test_el_tablero_del_gerente_incluye_ingresantes_de_sus_jefes(
    db_session: Session, add_person
) -> None:
    manager = add_person("t-manager-root", name="Gerente")
    team_manager = add_person("t-manager-team", name="Jefa de Operaciones", boss=manager)
    newcomer = add_person("t-new-indirect", name="Ana", boss=team_manager, newcomer=True)
    quest = _quest("t-mission-indirect", 10)
    db_session.add(quest)
    db_session.flush()
    db_session.add(QuestAssignment(person_id=newcomer.id, quest_id=quest.id, status="submitted"))
    db_session.flush()

    board = manager_board(db_session, manager_key="t-manager-root")

    assert [person.key for person in board.newcomers] == ["t-new-indirect"]
    assert [item.person for item in board.pending] == ["Ana"]


@pytest.mark.db
def test_quien_ocupa_un_puesto_aprobador_ve_lo_que_le_toca(db_session: Session, add_person) -> None:
    jefa = add_person("t-jefa")
    ana = add_person("t-ana", name="Ana", boss=jefa, newcomer=True)
    mesa = add_person("t-mesa", title="Referente de Mesa de Ayuda")
    by_position = _quest("t-casilla", 10)
    by_position.approver, by_position.approver_position_id = "position", mesa.position_id
    by_manager = _quest("t-almuerzo", 10)
    db_session.add_all([by_position, by_manager])
    db_session.flush()
    for quest in (by_position, by_manager):
        db_session.add(QuestAssignment(person_id=ana.id, quest_id=quest.id, status="submitted"))
    db_session.flush()

    board = manager_board(db_session, manager_key="t-mesa")

    # Solo la misión de su puesto; Ana no es de su equipo
    assert [item.quest_key for item in board.pending] == ["t-casilla"]
    assert board.newcomers == []
    # La jefa ve las dos: también puede decidir la del puesto
    jefa_board = manager_board(db_session, manager_key="t-jefa")
    assert {item.quest_key for item in jefa_board.pending} == {"t-casilla", "t-almuerzo"}


@pytest.mark.db
def test_el_tablero_del_jefe_muestra_lo_que_espera_algo_y_ordena_como_la_base(
    db_session: Session, add_person
) -> None:
    # Con acentos y minúsculas: el orden tiene que ser el de Postgres, no el de Python
    people = [add_person(f"t-{name}", name=name, newcomer=True) for name in ("Ángela", "ana")]
    quests = [_quest("t-m1", 10), _quest("t-m2", 20), _quest("t-m3", 30)]
    db_session.add_all(quests)
    db_session.flush()
    for person in people:
        for quest, status in zip(quests, ("pending", "submitted", "approved"), strict=True):
            db_session.add(QuestAssignment(person_id=person.id, quest_id=quest.id, status=status))
    db_session.flush()

    pending = [
        item for item in manager_board(db_session).pending if item.person in ("ana", "Ángela")
    ]

    # Primero lo entregado (lo que mueve el jefe), lo aprobado no aparece
    assert [item.status for item in pending] == ["submitted", "submitted", "pending", "pending"]
    # Dentro de cada estado, por nombre en el orden de la base (con su collation)
    by_db = db_session.scalars(
        select(Person.name).where(Person.key.in_(["t-Ángela", "t-ana"])).order_by(Person.name)
    ).all()
    assert [item.person for item in pending[:2]] == list(by_db)
    assert all(item.quest != "Misión t-m3" for item in pending)


@pytest.mark.db
def test_el_tablero_del_jefe_trae_claves_aprobador_y_la_ultima_evidencia(
    db_session: Session, add_person
) -> None:
    newcomer = add_person("t-ev-ana", name="Ana", newcomer=True)
    quest = _quest("t-ev-mision", 10)
    db_session.add(quest)
    db_session.flush()
    assignment = QuestAssignment(person_id=newcomer.id, quest_id=quest.id, status="submitted")
    db_session.add(assignment)
    db_session.flush()
    db_session.add_all(
        [
            Evidence(assignment_id=assignment.id, text="La primera vez."),
            Evidence(assignment_id=assignment.id, text="La segunda, con lo que faltaba."),
        ]
    )
    db_session.flush()

    [item] = [item for item in manager_board(db_session).pending if item.person_key == "t-ev-ana"]

    assert (item.quest_key, item.approver) == ("t-ev-mision", quest.approver)
    assert item.evidence == "La segunda, con lo que faltaba."


def _mission(board, key: str):
    return next(mission for mission in board.missions if mission.key == key)


@pytest.mark.db
def test_con_quien_hablar_sale_de_quien_ocupa_el_puesto_hoy(
    db_session: Session, add_person
) -> None:
    ana = add_person("t-ana", name="Ana", newcomer=True)
    pablo = add_person("t-pablo", name="Pablo", title="Referente de Logística")
    quest = _quest("t-almuerzo", 40)
    quest.contact_position_id = pablo.position_id
    db_session.add(quest)
    db_session.flush()
    db_session.add(QuestAssignment(person_id=ana.id, quest_id=quest.id))
    db_session.flush()

    board = employee_board("t-ana", db_session)
    assert _mission(board, "t-almuerzo").contact == "Pablo (Referente de Logística)"

    # Pablo deja el puesto y entra Lucía: la misión pendiente sigue al puesto
    lucia = add_person("t-lucia", name="Lucía", position=pablo.position)
    pablo.position_id = None
    db_session.flush()
    board = employee_board("t-ana", db_session)
    assert _mission(board, "t-almuerzo").contact == "Lucía (Referente de Logística)"

    # Dos personas en el puesto: vale cualquiera
    add_person("t-bruno", name="Bruno", position=lucia.position)
    board = employee_board("t-ana", db_session)
    assert _mission(board, "t-almuerzo").contact == "Bruno o Lucía (Referente de Logística)"


@pytest.mark.db
def test_con_quien_hablar_si_el_puesto_esta_vacante(db_session: Session, add_person) -> None:
    ana = add_person("t-ana", name="Ana", newcomer=True)
    vacante = Position(key="t-vacante", title="Referente de Logística", area="X")
    db_session.add(vacante)
    db_session.flush()
    quest = _quest("t-almuerzo", 40)
    quest.contact_position_id = vacante.id
    db_session.add(quest)
    db_session.flush()
    db_session.add(QuestAssignment(person_id=ana.id, quest_id=quest.id, status="rejected"))
    db_session.flush()

    mission = _mission(employee_board("t-ana", db_session), "t-almuerzo")

    assert mission.contact == "Referente de Logística (hoy vacante: preguntale a tu jefe)"


@pytest.mark.db
@pytest.mark.parametrize("status", ["submitted", "approved"])
def test_lo_ya_entregado_no_muestra_con_quien_hablar(
    db_session: Session, add_person, status: str
) -> None:
    ana = add_person("t-ana", name="Ana", newcomer=True)
    pablo = add_person("t-pablo", name="Pablo")
    quest = _quest("t-almuerzo", 40)
    quest.contact_position_id = pablo.position_id
    sin_contacto = _quest("t-otra", 10)
    db_session.add_all([quest, sin_contacto])
    db_session.flush()
    db_session.add(QuestAssignment(person_id=ana.id, quest_id=quest.id, status=status))
    db_session.add(QuestAssignment(person_id=ana.id, quest_id=sin_contacto.id))
    db_session.flush()

    board = employee_board("t-ana", db_session)

    assert _mission(board, "t-almuerzo").contact is None
    assert _mission(board, "t-otra").contact is None
