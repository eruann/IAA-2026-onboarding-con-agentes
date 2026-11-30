# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Catálogo ficticio y canjes. Titular: rol Experiencia.

La integración real con un vendedor de beneficios (Bonda, Betterfly) se diseña,
pero no se conecta en este TP.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.db.session import session_scope
from onboarding.game.board import employee_board
from onboarding.game.models import Person, Redemption
from onboarding.paths import load_data_yaml


class RewardError(ValueError):
    """El canje no se puede hacer. El mensaje es para mostrárselo a la persona."""


def list_rewards() -> list[dict]:
    """El catálogo de premios de data/rewards.yaml."""
    return load_data_yaml("rewards.yaml", required=True)


@dataclass(frozen=True)
class RewardOption:
    """Un premio del catálogo visto con los puntos de alguien."""

    key: str
    title: str
    cost: int
    missing: int  # cuántos puntos le faltan; 0 si le alcanza

    @property
    def affordable(self) -> bool:
        return self.missing == 0


def _is_valid_cost(cost: object) -> bool:
    return isinstance(cost, int) and not isinstance(cost, bool) and cost > 0


def reward_options(available: int) -> list[RewardOption]:
    """El catálogo, del más barato al más caro, con lo que falta para cada premio.

    Los premios con el costo mal cargado no aparecen: no se podrían canjear.
    """
    options = [
        RewardOption(
            reward["key"],
            reward.get("title") or reward["key"],
            reward["cost"],
            max(0, reward["cost"] - available),
        )
        for reward in list_rewards()
        if reward.get("key") and _is_valid_cost(reward.get("cost"))
    ]
    return sorted(options, key=lambda option: (option.cost, option.title))


def redeem(person_key: str, reward_key: str, session: Session | None = None) -> int:
    """Canjea un premio y devuelve los puntos disponibles que quedan.

    Lanza `RewardError` (un `ValueError`) si la persona o el premio no existen, o si
    no tiene puntos suficientes. El saldo es el mismo que muestra el tablero
    (`employee_board`). La fila de la persona se bloquea durante la operación para
    que dos canjes concurrentes no gasten el mismo saldo.
    """
    rewards_by_key = {reward.get("key"): reward for reward in list_rewards()}
    reward = rewards_by_key.get(reward_key)
    if reward is None:
        raise RewardError("Ese premio ya no está en el catálogo.")
    cost = reward.get("cost")
    title = reward.get("title") or reward_key
    if not _is_valid_cost(cost):
        raise RewardError(f"«{title}» no se puede canjear: su costo está mal cargado.")

    with session_scope(session, commit=True) as db_session:
        person = db_session.scalar(select(Person).where(Person.key == person_key).with_for_update())
        if person is None:
            raise RewardError("No encontramos a esa persona.")

        # El saldo sale del tablero, así lo que ve la persona y lo que valida el
        # canje no se pueden separar
        available = employee_board(person_key, db_session).available
        if available < cost:
            raise RewardError(
                f"Te faltan {cost - available} puntos para «{title}»: tenés {available}."
            )

        db_session.add(Redemption(person_id=person.id, reward_key=reward_key, points_spent=cost))
        db_session.flush()
        return available - cost


def redemption_history(person_key: str) -> list[dict]:
    """Canjes de una persona, del más nuevo al más viejo.

    Cada elemento incluye la clave del premio, su título actual en el catálogo,
    los puntos gastados y la fecha de canje en formato ISO.
    """
    with session_scope() as db_session:
        person_id = db_session.scalar(select(Person.id).where(Person.key == person_key))
        if person_id is None:
            return []

        rows = db_session.scalars(
            select(Redemption)
            .where(Redemption.person_id == person_id)
            .order_by(Redemption.created_at.desc(), Redemption.id.desc())
        ).all()

    titles = {reward.get("key"): reward.get("title") for reward in list_rewards()}
    return [
        {
            "reward_key": redemption.reward_key,
            "title": titles.get(redemption.reward_key, redemption.reward_key),
            "points_spent": redemption.points_spent,
            "created_at": redemption.created_at.isoformat(),
        }
        for redemption in rows
    ]
