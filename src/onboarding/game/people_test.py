import pytest
from sqlalchemy.orm import Session

from onboarding.game.models import Person, Position, QuestRow
from onboarding.game.people import (
    holder_names,
    list_people,
    org_chart_problems,
    person_card,
    team_for_manager,
)


@pytest.mark.db
def test_lista_primero_a_los_ingresantes_con_su_puesto(db_session: Session, add_person) -> None:
    jefa = add_person("t-jefa", name="AAA Jefa", title="Jefa")
    add_person("t-nuevo", name="ZZZ Nuevo", title="Analista", area="Ops", boss=jefa, newcomer=True)

    cards = {card.key: card for card in list_people(db_session)}
    keys = list(cards)

    assert keys.index("t-nuevo") < keys.index("t-jefa")
    nuevo = cards["t-nuevo"]
    assert (nuevo.name, nuevo.role, nuevo.area, nuevo.is_newcomer) == (
        "ZZZ Nuevo",
        "Analista",
        "Ops",
        True,
    )
    # Es jefe quien tiene puestos a cargo
    assert cards["t-jefa"].is_manager and not nuevo.is_manager


@pytest.mark.db
def test_tambien_entra_como_jefe_quien_aprueba_misiones_por_puesto(
    db_session: Session, add_person
) -> None:
    mesa = add_person("t-mesa", title="Referente de Mesa de Ayuda")
    db_session.add(
        QuestRow(
            key="t-casilla",
            title="Casilla",
            description="Algo",
            points=10,
            approver="position",
            approver_position_id=mesa.position_id,
            evidence_required="Una prueba",
        )
    )
    db_session.flush()

    card = next(card for card in list_people(db_session) if card.key == "t-mesa")

    assert card.is_manager


def test_la_tarjeta_de_una_persona_tiene_lo_que_muestra_la_interfaz() -> None:
    position = Position(key="p", title="Analista", area="Operaciones")
    person = Person(key="k", name="Ana", is_newcomer=True, position=position)

    card = person_card(person)

    assert (card.name, card.role, card.area, card.is_newcomer) == (
        "Ana",
        "Analista",
        "Operaciones",
        True,
    )
    assert person_card(Person(key="k", name="Sin puesto")).role == ""


@pytest.mark.db
def test_devuelve_el_equipo_con_los_reportes_indirectos(db_session: Session, add_person) -> None:
    gerente = add_person("t-gerente")
    jefa = add_person("t-jefa", boss=gerente)
    add_person("t-ana", boss=jefa, newcomer=True)
    add_person("t-otro-jefe")

    assert [p.key for p in team_for_manager("t-jefa", db_session)] == ["t-ana"]
    assert {p.key for p in team_for_manager("t-gerente", db_session)} == {"t-jefa", "t-ana"}


@pytest.mark.db
def test_quien_entra_a_un_puesto_hereda_el_equipo(db_session: Session, add_person) -> None:
    jefa = add_person("t-jefa")
    add_person("t-ana", boss=jefa, newcomer=True)
    # Llega otra persona al mismo puesto (reemplazo o puesto compartido)
    add_person("t-reemplazo", position=jefa.position)

    team = team_for_manager("t-reemplazo", db_session)

    # El equipo es el del puesto; quien comparte el puesto no es parte del equipo
    assert [p.key for p in team] == ["t-ana"]


@pytest.mark.db
def test_un_ciclo_en_el_organigrama_no_cuelga(db_session: Session, add_person) -> None:
    a = add_person("t-a")
    b = add_person("t-b", boss=a)
    a.position.reports_to = b.position_id
    db_session.flush()

    assert [p.key for p in team_for_manager("t-a", db_session)] == ["t-b"]


@pytest.mark.db
@pytest.mark.parametrize("manager_key", ["no-existe", "t-sin-equipo", "t-sin-puesto"])
def test_sin_equipo_devuelve_lista_vacia(db_session: Session, add_person, manager_key: str) -> None:
    add_person("t-sin-equipo")
    db_session.add(Person(key="t-sin-puesto", name="Sin puesto"))
    db_session.flush()

    assert team_for_manager(manager_key, db_session) == []


def test_marca_lo_que_no_cierra_del_organigrama() -> None:
    positions = [
        {"key": "P1", "title": "A", "area": "X", "reports_to": "P2"},
        {"key": "P2", "title": "B", "area": "X", "reports_to": "P1"},
        {"key": "P3", "title": "C", "area": "X", "reports_to": "P9"},
        {"key": "P4", "title": "Mesa", "area": "X"},
    ]
    people = [{"key": "E1", "position": "P1"}, {"key": "E2", "position": "P8"}]
    quests = [
        {"key": "q1", "approver_position": "P4"},
        {"key": "q2", "approver_position": "P7"},
        {"key": "q3", "approver": "manager"},
        {"key": "q4", "contact_position": "P1"},
        {"key": "q5", "contact_position": "P4"},
        {"key": "q6", "contact_position": "P6"},
    ]

    problems = org_chart_problems(positions, people, quests)

    assert problems == [
        "P1: el organigrama vuelve sobre sí mismo",
        "P2: el organigrama vuelve sobre sí mismo",
        "P3: reports_to P9 no existe",
        "E2: position P8 no existe",
        "misión q1: el puesto P4 está vacante",
        "misión q2: approver_position P7 no existe",
        "misión q5: el puesto P4 está vacante",
        "misión q6: contact_position P6 no existe",
    ]


@pytest.mark.db
def test_quienes_ocupan_cada_puesto(db_session: Session, add_person) -> None:
    pablo = add_person("t-pablo", name="Pablo")
    add_person("t-ana", name="Ana", position=pablo.position)
    vacante = Position(key="t-vacante", title="Vacante", area="X")
    db_session.add(vacante)
    db_session.flush()

    names = holder_names(db_session, [pablo.position_id, vacante.id])

    assert names == {pablo.position_id: ["Ana", "Pablo"]}
    assert holder_names(db_session, []) == {}
