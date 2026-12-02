# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Las personas de la empresa, para elegir con quién entrar a la interfaz."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.db.session import session_scope
from onboarding.game.models import Person


@dataclass(frozen=True)
class PersonCard:
    key: str
    name: str
    role: str
    area: str
    is_newcomer: bool
    is_manager: bool


def list_people(session: Session | None = None) -> list[PersonCard]:
    """Todas las personas, primero los ingresantes y después por nombre."""
    query = select(Person).order_by(Person.is_newcomer.desc(), Person.name)
    with session_scope(session) as db_session:
        return [person_card(person) for person in db_session.scalars(query)]


def team_for_manager(manager_key: str, session: Session | None = None) -> list[PersonCard]:
    """El equipo del jefe, incluidos los reportes indirectos, en orden de la base.

    Si la clave no corresponde a una persona marcada como jefe, devuelve una
    lista vacía. También queda vacía si el jefe todavía no tiene personas a cargo.
    """
    with session_scope(session) as db_session:
        manager = db_session.scalar(select(Person).where(Person.key == manager_key))
        if manager is None or not manager.is_manager:
            return []
        team_keys: set[str] = set()
        reporting_to = {manager_key}
        while reporting_to:
            direct_report_keys = set(
                db_session.scalars(select(Person.key).where(Person.manager_key.in_(reporting_to)))
            )
            direct_report_keys.discard(manager_key)
            new_report_keys = direct_report_keys - team_keys
            if not new_report_keys:
                break
            team_keys.update(new_report_keys)
            reporting_to = new_report_keys

        if not team_keys:
            return []
        query = (
            select(Person)
            .where(Person.key.in_(team_keys))
            .order_by(Person.is_newcomer.desc(), Person.name)
        )
        return [person_card(person) for person in db_session.scalars(query)]


def person_card(person: Person) -> PersonCard:
    return PersonCard(
        person.key, person.name, person.role, person.area, person.is_newcomer, person.is_manager
    )
