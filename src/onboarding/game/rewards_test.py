from contextlib import contextmanager

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import onboarding.game.rewards as rewards
from onboarding.game.board import employee_board
from onboarding.game.models import Person, QuestAssignment, QuestRow, Redemption

CATALOG = [
    {"key": "coffee", "title": "Café", "cost": 40},
    {"key": "course", "title": "Curso", "cost": 100},
]


def _catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rewards, "load_data_yaml", lambda name, required=False: CATALOG)


def _person_with_points(session: Session, points: int) -> Person:
    person = Person(key="t-reward-user", name="Ana", role="Analista", area="X")
    quest = QuestRow(
        key="t-reward-quest",
        title="Misión",
        description="Algo",
        points=points,
        approver="manager",
        evidence_required="Una prueba",
    )
    session.add_all([person, quest])
    session.flush()
    session.add(QuestAssignment(person_id=person.id, quest_id=quest.id, status="approved"))
    session.flush()
    return person


def _redemptions(person: Person):
    # Solo los de la persona del test: la base de desarrollo puede tener canjes reales
    return select(func.count()).select_from(Redemption).where(Redemption.person_id == person.id)


def test_lista_el_catalogo_desde_rewards_yaml(monkeypatch: pytest.MonkeyPatch) -> None:
    _catalog(monkeypatch)

    assert rewards.list_rewards() == CATALOG


@pytest.mark.db
def test_canjea_y_devuelve_el_saldo_restante(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _catalog(monkeypatch)
    person = _person_with_points(db_session, 100)

    remaining = rewards.redeem("t-reward-user", "coffee", db_session)

    assert remaining == 60
    redemption = db_session.scalar(select(Redemption).where(Redemption.person_id == person.id))
    assert (redemption.reward_key, redemption.points_spent) == ("coffee", 40)


@pytest.mark.db
def test_rechaza_saldo_insuficiente_sin_guardar_el_canje(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _catalog(monkeypatch)
    person = _person_with_points(db_session, 50)

    with pytest.raises(rewards.RewardError, match="Te faltan 50 puntos para «Curso»: tenés 50"):
        rewards.redeem("t-reward-user", "course", db_session)

    assert db_session.scalar(_redemptions(person)) == 0


@pytest.mark.db
def test_canjear_dos_veces_no_permite_gastar_el_mismo_saldo(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _catalog(monkeypatch)
    person = _person_with_points(db_session, 50)

    assert rewards.redeem("t-reward-user", "coffee", db_session) == 10
    with pytest.raises(rewards.RewardError, match="Te faltan 30 puntos para «Café»: tenés 10"):
        rewards.redeem("t-reward-user", "coffee", db_session)

    assert db_session.scalar(_redemptions(person)) == 1


@pytest.mark.db
def test_el_saldo_del_canje_es_el_mismo_que_muestra_el_tablero(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _catalog(monkeypatch)
    person = _person_with_points(db_session, 100)
    # Una misión entregada pero sin aprobar no suma, ni en el tablero ni en el canje
    pending = QuestRow(
        key="t-reward-pending",
        title="Otra misión",
        description="Algo",
        points=50,
        approver="manager",
        evidence_required="Una prueba",
    )
    db_session.add(pending)
    db_session.flush()
    db_session.add(QuestAssignment(person_id=person.id, quest_id=pending.id, status="submitted"))
    db_session.flush()

    remaining = rewards.redeem("t-reward-user", "coffee", db_session)

    assert remaining == 60
    assert employee_board("t-reward-user", db_session).available == remaining


@pytest.mark.db
def test_historial_muestra_canjes_mas_nuevos_primero(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _catalog(monkeypatch)
    person = _person_with_points(db_session, 100)
    db_session.add_all(
        [
            Redemption(
                person_id=person.id,
                reward_key="coffee",
                points_spent=40,
            ),
            Redemption(
                person_id=person.id,
                reward_key="course",
                points_spent=100,
            ),
        ]
    )
    db_session.flush()

    @contextmanager
    def use_test_session(session=None, commit=False):
        yield db_session

    monkeypatch.setattr(rewards, "session_scope", use_test_session)

    history = rewards.redemption_history("t-reward-user")

    assert [item["reward_key"] for item in history] == ["course", "coffee"]
    assert [item["title"] for item in history] == ["Curso", "Café"]
    assert [item["points_spent"] for item in history] == [100, 40]


@pytest.mark.db
def test_persona_inexistente_no_puede_canjear(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _catalog(monkeypatch)

    with pytest.raises(rewards.RewardError, match="No encontramos a esa persona"):
        rewards.redeem("no-existe", "coffee", db_session)


def test_premio_inexistente_no_puede_canjear(monkeypatch: pytest.MonkeyPatch) -> None:
    _catalog(monkeypatch)

    with pytest.raises(rewards.RewardError, match="ya no está en el catálogo"):
        rewards.redeem("t-reward-user", "unknown")


def test_premio_con_costo_mal_cargado_no_se_canjea(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        rewards,
        "load_data_yaml",
        lambda name, required=False: [{"key": "x", "title": "X", "cost": 0}],
    )

    with pytest.raises(rewards.RewardError, match="«X» no se puede canjear"):
        rewards.redeem("t-reward-user", "x")


def test_el_error_de_canje_sigue_siendo_un_value_error() -> None:
    # Quien ya atrapaba ValueError sigue andando
    assert issubclass(rewards.RewardError, ValueError)


def test_las_opciones_dicen_cuanto_falta_para_cada_premio(monkeypatch: pytest.MonkeyPatch) -> None:
    catalog = [
        {"key": "course", "title": "Curso", "cost": 100},
        {"key": "coffee", "title": "Café", "cost": 40},
        {"key": "broken", "title": "Roto", "cost": 0},
    ]
    monkeypatch.setattr(rewards, "load_data_yaml", lambda name, required=False: catalog)

    options = rewards.reward_options(60)

    assert [(o.key, o.missing, o.affordable) for o in options] == [
        ("coffee", 0, True),
        ("course", 40, False),
    ]
