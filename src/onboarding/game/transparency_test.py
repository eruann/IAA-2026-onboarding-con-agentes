import pytest
from sqlalchemy.orm import Session

import onboarding.game.transparency as transparency
from onboarding.game.missions import apply_agent_review, decide_mission, submit_evidence
from onboarding.game.models import Person, QuestAssignment, QuestRow, Redemption
from onboarding.game.transparency import StoredNote, stored_data


def _quest(key: str, approver: str) -> QuestRow:
    return QuestRow(
        key=key,
        title=f"Misión {key}",
        description="Descripción",
        points=40,
        approver=approver,
        evidence_required="Contá qué hiciste.",
    )


@pytest.fixture
def ana(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Person:
    monkeypatch.setattr(
        transparency, "list_rewards", lambda: [{"key": "t-cafe", "title": "Café", "cost": 40}]
    )
    jefa = Person(key="tr-jefa", name="Marcela", role="Jefa", area="X", is_manager=True)
    ana = Person(
        key="tr-ana",
        name="Ana",
        role="Analista",
        area="Operaciones",
        is_newcomer=True,
        manager_key="tr-jefa",
    )
    otra = Person(key="tr-otra", name="Otra", role="Analista", area="X", is_newcomer=True)
    quests = [_quest("tr-jefe", "manager"), _quest("tr-agente", "agent")]
    db_session.add_all([jefa, ana, otra, *quests])
    db_session.flush()
    db_session.add_all(
        [QuestAssignment(person_id=p.id, quest_id=q.id) for p in (ana, otra) for q in quests]
    )
    db_session.flush()
    return ana


@pytest.mark.db
def test_muestra_los_datos_de_la_persona_con_su_jefe(db_session: Session, ana: Person) -> None:
    data = stored_data("tr-ana", db_session)

    assert ("Jefe directo", "Marcela") in data.profile
    assert ("Área", "Operaciones") in data.profile
    assert data.evidences == [] and data.decisions == [] and data.redemptions == []
    assert data.agent_notes == []


@pytest.mark.db
def test_muestra_evidencias_decisiones_y_canjes_solo_de_esa_persona(
    db_session: Session, ana: Person
) -> None:
    submit_evidence("tr-ana", "tr-jefe", "Almorcé con Pablo.", db_session)
    decide_mission("tr-jefa", "tr-ana", "tr-jefe", "approved", db_session)
    submit_evidence("tr-ana", "tr-agente", "Leí la guía.", db_session)
    apply_agent_review("tr-ana", "tr-agente", "incomplete", "Contá dos prácticas.", db_session)
    submit_evidence("tr-otra", "tr-jefe", "Lo de otra persona.", db_session)
    db_session.add(Redemption(person_id=ana.id, reward_key="t-cafe", points_spent=40))
    db_session.flush()

    data = stored_data("tr-ana", db_session)

    assert {e.text for e in data.evidences} == {"Almorcé con Pablo.", "Leí la guía."}
    by_quest = {d.quest: d for d in data.decisions}
    assert (by_quest["Misión tr-jefe"].decision, by_quest["Misión tr-jefe"].by) == (
        "Aprobada",
        "Marcela",
    )
    agent = by_quest["Misión tr-agente"]
    # El agente no rechaza: devuelve la entrega incompleta
    assert (agent.decision, agent.by) == ("Incompleta", "El agente")
    assert data.agent_notes == [StoredNote("Misión tr-agente", "Contá dos prácticas.")]
    assert [(r.reward, r.points) for r in data.redemptions] == [("Café", 40)]


@pytest.mark.db
def test_la_nota_del_agente_es_la_de_la_ultima_entrega(db_session: Session, ana: Person) -> None:
    submit_evidence("tr-ana", "tr-agente", "Leí la guía.", db_session)
    apply_agent_review("tr-ana", "tr-agente", "incomplete", "Contá dos prácticas.", db_session)
    submit_evidence("tr-ana", "tr-agente", "Leí la guía: practico A y B.", db_session)
    apply_agent_review("tr-ana", "tr-agente", "approved", "Cuenta las dos.", db_session)

    data = stored_data("tr-ana", db_session)

    # La nota vieja ya no está en la base: no se muestra ni se pega a la decisión vieja
    assert data.agent_notes == [
        StoredNote("Misión tr-agente", "Recomienda aprobarla: Cuenta las dos.")
    ]
    assert [(d.decision, d.by) for d in data.decisions] == [("Incompleta", "El agente")]


@pytest.mark.db
def test_sin_nota_del_agente_cuando_decide_el_jefe(db_session: Session, ana: Person) -> None:
    submit_evidence("tr-ana", "tr-agente", "Leí la guía.", db_session)
    apply_agent_review("tr-ana", "tr-agente", "approved", "Está completa.", db_session)
    decide_mission("tr-jefa", "tr-ana", "tr-agente", "approved", db_session)

    data = stored_data("tr-ana", db_session)

    assert data.agent_notes == []
    assert [(d.decision, d.by) for d in data.decisions] == [("Aprobada", "Marcela")]


@pytest.mark.db
def test_persona_que_no_existe(db_session: Session) -> None:
    assert stored_data("no-existe", db_session) is None
