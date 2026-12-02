import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from onboarding.game.data import sync_game_data
from onboarding.game.models import Person, Position, QuestAssignment, QuestRow
from onboarding.game.people import org_chart_problems
from onboarding.paths import load_data_yaml

POSITIONS = [
    # El de arriba viene después a propósito: reports_to se resuelve en otra vuelta
    {"key": "data-test-analista", "title": "Analista", "area": "X", "reports_to": "data-test-jefa"},
    {"key": "data-test-jefa", "title": "Jefa", "area": "X"},
]
PEOPLE = [
    {
        "key": "data-test-nuevo",
        "name": "Nuevo",
        "position": "data-test-analista",
        "is_newcomer": True,
    }
]
QUESTS = [
    {
        "key": "data-test-mision",
        "title": "Misión",
        "description": "Algo",
        "points": 10,
        "approver": "manager",
        "evidence_required": "Una prueba",
    }
]


def _position(session: Session, key: str) -> Position:
    return session.scalar(select(Position).where(Position.key == key))


@pytest.mark.db
def test_carga_puestos_personas_y_misiones_y_asigna_sin_duplicar(db_session: Session) -> None:
    sync_game_data(db_session, POSITIONS, PEOPLE, QUESTS)
    sync_game_data(db_session, POSITIONS, PEOPLE, QUESTS)

    person = db_session.scalar(select(Person).where(Person.key == "data-test-nuevo"))
    quest = db_session.scalar(select(QuestRow).where(QuestRow.key == "data-test-mision"))
    assignments = db_session.scalar(
        select(func.count(QuestAssignment.id)).where(
            QuestAssignment.person_id == person.id, QuestAssignment.quest_id == quest.id
        )
    )
    assert assignments == 1
    assert person.position.key == "data-test-analista"
    assert person.position.reports_to == _position(db_session, "data-test-jefa").id


@pytest.mark.db
def test_si_cambian_los_datos_actualiza_puesto_persona_y_mision(db_session: Session) -> None:
    sync_game_data(db_session, POSITIONS, PEOPLE, QUESTS)

    positions = [
        {"key": "data-test-analista", "title": "Analista Sr.", "area": "Y"},
        POSITIONS[1],
    ]
    people = [{**PEOPLE[0], "name": "Otro", "is_newcomer": False, "position": "data-test-jefa"}]
    quests = [
        {
            **QUESTS[0],
            "title": "Misión nueva",
            "points": 25,
            "approver": "position",
            "approver_position": "data-test-jefa",
            "contact_position": "data-test-analista",
        }
    ]
    sync_game_data(db_session, positions, people, quests)

    person = db_session.scalar(select(Person).where(Person.key == "data-test-nuevo"))
    quest = db_session.scalar(select(QuestRow).where(QuestRow.key == "data-test-mision"))
    analista = _position(db_session, "data-test-analista")
    jefa = _position(db_session, "data-test-jefa")
    assert (person.name, person.is_newcomer, person.position_id) == ("Otro", False, jefa.id)
    assert (analista.title, analista.area, analista.reports_to) == ("Analista Sr.", "Y", None)
    assert (quest.title, quest.points, quest.approver_position_id) == ("Misión nueva", 25, jefa.id)
    assert quest.contact_position_id == analista.id


@pytest.mark.db
def test_un_contact_position_que_no_existe_queda_vacio(db_session: Session) -> None:
    quests = [{**QUESTS[0], "contact_position": "data-test-no-existe"}]

    sync_game_data(db_session, POSITIONS, PEOPLE, quests)

    quest = db_session.scalar(select(QuestRow).where(QuestRow.key == "data-test-mision"))
    assert quest.contact_position_id is None


def test_el_organigrama_de_data_es_coherente() -> None:
    positions = load_data_yaml("positions.yaml", required=True)
    people = load_data_yaml("people.yaml", required=True)
    quests = load_data_yaml("quests.yaml", required=True)

    assert org_chart_problems(positions, people, quests) == []
    keys = [person["key"] for person in people]
    assert len(keys) == len(set(keys)), "hay legajos repetidos"
