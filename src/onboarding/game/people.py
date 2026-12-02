# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Las personas de la empresa y el organigrama: quién ocupa cada puesto y qué
puestos dependen de cuál.

Lo pendiente sigue al puesto: el equipo de un jefe es la gente que ocupa los puestos
que dependen del suyo, así que quien entra a un puesto hereda su equipo.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from onboarding.db.session import session_scope
from onboarding.game.models import Person, Position, QuestRow


@dataclass(frozen=True)
class PersonCard:
    key: str  # legajo
    name: str
    role: str  # título del puesto
    area: str
    is_newcomer: bool
    # Entra como jefe: su puesto tiene puestos a cargo o aprueba alguna misión
    is_manager: bool


def list_people(session: Session | None = None) -> list[PersonCard]:
    """Todas las personas, primero los ingresantes y después por nombre."""
    query = (
        select(Person)
        .options(selectinload(Person.position))
        .order_by(Person.is_newcomer.desc(), Person.name)
    )
    with session_scope(session) as db_session:
        return person_cards(db_session, db_session.scalars(query))


def team_for_manager(manager_key: str, session: Session | None = None) -> list[PersonCard]:
    """El equipo del jefe: quienes ocupan los puestos que dependen del suyo, directa o
    indirectamente, en orden de la base.

    No incluye a quien comparte su mismo puesto. Si la clave no existe, la persona no
    tiene puesto o su puesto no tiene puestos a cargo, devuelve una lista vacía.
    """
    with session_scope(session) as db_session:
        manager = db_session.scalar(select(Person).where(Person.key == manager_key))
        if manager is None or manager.position_id is None:
            return []
        team_positions = _positions_below(db_session, manager.position_id)
        if not team_positions:
            return []
        query = (
            select(Person)
            .options(selectinload(Person.position))
            .where(Person.position_id.in_(team_positions), Person.id != manager.id)
            .order_by(Person.is_newcomer.desc(), Person.name)
        )
        return person_cards(db_session, db_session.scalars(query))


def holder_names(session: Session, position_ids: Iterable[int]) -> dict[int, list[str]]:
    """Quiénes ocupan hoy cada puesto, por nombre. Un puesto vacante no aparece."""
    ids = set(position_ids)
    if not ids:
        return {}
    names: dict[int, list[str]] = {}
    query = select(Person.position_id, Person.name).where(Person.position_id.in_(ids))
    for position_id, name in session.execute(query.order_by(Person.name)):
        names.setdefault(position_id, []).append(name)
    return names


def _positions_below(session: Session, position_id: int) -> set[int]:
    # Recorre el organigrama hacia abajo; si hubiera un ciclo, corta igual
    found: set[int] = set()
    frontier = {position_id}
    while frontier:
        below = set(session.scalars(select(Position.id).where(Position.reports_to.in_(frontier))))
        frontier = below - found - {position_id}
        found |= frontier
    return found


def person_cards(session: Session, people: Iterable[Person]) -> list[PersonCard]:
    """Las tarjetas de varias personas, con su puesto y si entran como jefe."""
    people = list(people)
    if not people:
        return []
    managing = set(
        session.scalars(select(Position.reports_to).where(Position.reports_to.is_not(None)))
    )
    managing |= set(
        session.scalars(
            select(QuestRow.approver_position_id).where(QuestRow.approver_position_id.is_not(None))
        )
    )
    return [person_card(person, person.position_id in managing) for person in people]


def person_card(person: Person, is_manager: bool = False) -> PersonCard:
    position = person.position
    return PersonCard(
        person.key,
        person.name,
        position.title if position else "",
        position.area if position else "",
        person.is_newcomer,
        is_manager,
    )


def org_chart_problems(
    positions: list[dict], people: list[dict], quests: list[dict] | None = None
) -> list[str]:
    """Lo que no cierra entre data/positions.yaml, people.yaml y quests.yaml: un puesto
    o una persona que apunta a un puesto que no existe, un puesto que depende de sí
    mismo (directa o indirectamente) o una misión que aprueba un puesto vacante o que
    manda a hablar con uno."""
    problems = []
    by_key = {position["key"]: position for position in positions}
    for position in positions:
        boss = position.get("reports_to")
        if boss is not None and boss not in by_key:
            problems.append(f"{position['key']}: reports_to {boss} no existe")
            continue
        seen = {position["key"]}
        while boss is not None and boss in by_key:
            if boss in seen:
                problems.append(f"{position['key']}: el organigrama vuelve sobre sí mismo")
                break
            seen.add(boss)
            boss = by_key[boss].get("reports_to")
    occupied = set()
    for person in people:
        position = person.get("position")
        if position not in by_key:
            problems.append(f"{person['key']}: position {position} no existe")
        occupied.add(position)
    for quest in quests or []:
        for field in ("approver_position", "contact_position"):
            position = quest.get(field)
            if position is None:
                continue
            if position not in by_key:
                problems.append(f"misión {quest['key']}: {field} {position} no existe")
            elif position not in occupied:
                problems.append(f"misión {quest['key']}: el puesto {position} está vacante")
    return problems
