import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from onboarding.game.data import sync_game_data
from onboarding.game.models import Person, QuestAssignment, QuestRow
from onboarding.paths import load_data_yaml

PEOPLE = [
    {
        "key": "data-test-nuevo",
        "name": "Nuevo",
        "role": "Analista",
        "area": "X",
        "is_newcomer": True,
        "is_manager": False,
        "manager_key": "data-test-manager",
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


@pytest.mark.db
def test_carga_personas_y_misiones_y_asigna_sin_duplicar(db_session: Session) -> None:
    sync_game_data(db_session, PEOPLE, QUESTS)
    sync_game_data(db_session, PEOPLE, QUESTS)

    person = db_session.scalar(select(Person).where(Person.key == "data-test-nuevo"))
    quest = db_session.scalar(select(QuestRow).where(QuestRow.key == "data-test-mision"))
    assignments = db_session.scalar(
        select(func.count(QuestAssignment.id)).where(
            QuestAssignment.person_id == person.id, QuestAssignment.quest_id == quest.id
        )
    )
    assert assignments == 1


@pytest.mark.db
def test_si_cambian_los_datos_actualiza_la_persona_y_la_mision(db_session: Session) -> None:
    sync_game_data(db_session, PEOPLE, QUESTS)

    people = [{**PEOPLE[0], "name": "Otro", "role": "Líder", "area": "Y", "is_newcomer": False}]
    quests = [{**QUESTS[0], "title": "Misión nueva", "points": 25}]
    people[0]["is_manager"] = True
    people[0]["manager_key"] = None
    sync_game_data(db_session, people, quests)

    person = db_session.scalar(select(Person).where(Person.key == "data-test-nuevo"))
    quest = db_session.scalar(select(QuestRow).where(QuestRow.key == "data-test-mision"))
    assert (
        person.name,
        person.role,
        person.area,
        person.is_newcomer,
        person.is_manager,
        person.manager_key,
    ) == (
        "Otro",
        "Líder",
        "Y",
        False,
        True,
        None,
    )
    assert (quest.title, quest.points) == ("Misión nueva", 25)


def test_la_jefatura_de_people_yaml_es_coherente() -> None:
    people = load_data_yaml("people.yaml", required=True)
    by_key = {person["key"]: person for person in people}
    for person in people:
        manager_key = person.get("manager_key")
        if manager_key is None:
            continue
        assert manager_key != person["key"], f"{person['key']} es su propio jefe"
        assert manager_key in by_key, f"{person['key']}: no existe {manager_key}"
        assert by_key[manager_key].get("is_manager") is True, (
            f"{person['key']} reporta a {manager_key}, que no tiene is_manager: true"
        )
        # Subiendo por la línea de reporte no se vuelve a pasar por nadie
        seen = {person["key"]}
        current = manager_key
        while current is not None:
            assert current not in seen, f"ciclo en la línea de reporte de {person['key']}"
            seen.add(current)
            current = by_key[current].get("manager_key")
