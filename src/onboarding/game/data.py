# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Carga los puestos, las personas y las misiones de data/*.yaml en las tablas del juego.

La usa el seed. Es idempotente: actualiza por `key` y no duplica asignaciones.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.game.models import Person, Position, QuestAssignment, QuestRow


def sync_game_data(
    session: Session, positions: list[dict], people: list[dict], quests: list[dict]
) -> None:
    """Puestos, personas y misiones a la base; cada ingresante queda con todas las
    misiones. Un `reports_to`, `position` o `approver_position` que no existe queda
    vacío, igual que un `contact_position` (el seed avisa antes con `org_chart_problems`)."""
    positions_by_key = {row.key: row for row in session.scalars(select(Position)).all()}
    for data in positions:
        position = positions_by_key.get(data["key"])
        if position is None:
            position = Position(key=data["key"])
            session.add(position)
            positions_by_key[position.key] = position
        position.title = data["title"]
        position.area = data["area"]
    session.flush()
    # Segunda vuelta: el puesto de arriba puede venir después en el archivo
    for data in positions:
        boss = positions_by_key.get(data.get("reports_to") or "")
        positions_by_key[data["key"]].reports_to = boss.id if boss else None

    people_by_key = {person.key: person for person in session.scalars(select(Person)).all()}
    for data in people:
        person = people_by_key.get(data["key"])
        if person is None:
            person = Person(key=data["key"])
            session.add(person)
            people_by_key[person.key] = person
        person.name = data["name"]
        person.is_newcomer = data["is_newcomer"]
        position = positions_by_key.get(data.get("position") or "")
        person.position_id = position.id if position else None

    quests_by_key = {quest.key: quest for quest in session.scalars(select(QuestRow)).all()}
    for data in quests:
        fields = {
            key: value
            for key, value in data.items()
            if key not in ("approver_position", "contact_position")
        }
        for name in ("approver_position", "contact_position"):
            position = positions_by_key.get(data.get(name) or "")
            fields[f"{name}_id"] = position.id if position else None
        quest = quests_by_key.get(data["key"])
        if quest is None:
            quest = QuestRow(**fields)
            session.add(quest)
            quests_by_key[quest.key] = quest
        else:
            for key, value in fields.items():
                if key != "key":
                    setattr(quest, key, value)

    session.flush()
    newcomers = session.scalars(select(Person).where(Person.is_newcomer.is_(True))).all()
    existing_assignments = set(
        session.execute(select(QuestAssignment.person_id, QuestAssignment.quest_id)).all()
    )
    for person in newcomers:
        for quest in quests_by_key.values():
            pair = (person.id, quest.id)
            if pair not in existing_assignments:
                session.add(QuestAssignment(person_id=person.id, quest_id=quest.id))
                existing_assignments.add(pair)
