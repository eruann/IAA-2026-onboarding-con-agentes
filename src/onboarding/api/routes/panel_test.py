from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.api.main import create_app
from onboarding.db.session import get_session
from onboarding.game.models import Evidence, Person, QuestAssignment, QuestRow


class _ResultadoVacio:
    def all(self) -> list:
        return []


class _SesionVacia:
    """Sesión falsa sin datos: el panel se puede probar sin Postgres."""

    def scalars(self, _statement: object) -> _ResultadoVacio:
        return _ResultadoVacio()

    def execute(self, _statement: object) -> _ResultadoVacio:
        return _ResultadoVacio()


def _cliente_con_sesion(session: object) -> Iterator[TestClient]:
    app: FastAPI = create_app()
    app.dependency_overrides[get_session] = lambda: session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def cliente_sin_datos() -> Iterator[TestClient]:
    yield from _cliente_con_sesion(_SesionVacia())


@pytest.fixture
def cliente_con_base(db_session: Session) -> Iterator[TestClient]:
    yield from _cliente_con_sesion(db_session)


def test_panel_sin_datos_renderiza_los_mensajes_vacios(cliente_sin_datos: TestClient) -> None:
    response = cliente_sin_datos.get("/panel")

    assert response.status_code == 200
    assert "Panel del jefe" in response.text
    assert "Nada pendiente." in response.text
    assert "Todavía no hay datos" in response.text


def _quest(key: str, title: str) -> QuestRow:
    return QuestRow(
        key=key,
        title=title,
        description="Descripción",
        points=10,
        approver="manager",
        evidence_required="Confirmación",
    )


@pytest.mark.db
def test_panel_muestra_primero_lo_que_espera_aprobacion(
    db_session: Session, cliente_con_base: TestClient
) -> None:
    person = Person(
        key="panel-test-ingresante",
        name="Ingresante de prueba",
        role="Analista",
        area="Operaciones",
        is_newcomer=True,
    )
    # "Armar" va antes que "Conocer" por título: si el panel ordenara solo por
    # título, la pendiente quedaría primero.
    pendiente = _quest("panel-test-pendiente", "Armar el escritorio")
    entregada = _quest("panel-test-entregada", "Conocer el equipo")
    aprobada = _quest("panel-test-aprobada", "Firmar el contrato")
    db_session.add_all([person, pendiente, entregada, aprobada])
    db_session.flush()
    db_session.add_all(
        [
            QuestAssignment(person_id=person.id, quest_id=pendiente.id, status="pending"),
            QuestAssignment(person_id=person.id, quest_id=entregada.id, status="submitted"),
            QuestAssignment(person_id=person.id, quest_id=aprobada.id, status="approved"),
        ]
    )
    db_session.flush()

    response = cliente_con_base.get("/panel")

    assert response.status_code == 200
    html = response.text
    assert "Ingresante de prueba — Analista, Operaciones" in html
    assert "<td>Esperando aprobación</td>" in html
    assert "<td>Pendiente</td>" in html
    assert html.index("Conocer el equipo") < html.index("Armar el escritorio")
    # Lo aprobado ya no necesita nada del jefe.
    assert "Firmar el contrato" not in html


@pytest.mark.db
def test_panel_filtra_el_equipo_del_jefe(db_session: Session, cliente_con_base: TestClient) -> None:
    manager = Person(
        key="panel-test-jefa",
        name="Jefa de prueba",
        role="Jefa",
        area="Operaciones",
        is_newcomer=False,
        is_manager=True,
    )
    team_lead = Person(
        key="panel-test-team-lead",
        name="Referente del equipo",
        role="Referente",
        area="Operaciones",
        is_newcomer=False,
        is_manager=True,
        manager_key="panel-test-jefa",
    )
    assigned = Person(
        key="panel-test-equipo",
        name="Integrante del equipo",
        role="Analista",
        area="Operaciones",
        is_newcomer=True,
        manager_key="panel-test-team-lead",
    )
    other = Person(
        key="panel-test-otro",
        name="Otra persona",
        role="Analista",
        area="Compras",
        is_newcomer=True,
    )
    quest = _quest("panel-test-filtered", "Misión del equipo")
    db_session.add_all([manager, team_lead, assigned, other, quest])
    db_session.flush()
    db_session.add(QuestAssignment(person_id=assigned.id, quest_id=quest.id, status="submitted"))
    db_session.flush()

    response = cliente_con_base.get("/panel", params={"manager_key": manager.key})

    assert response.status_code == 200
    assert "Integrante del equipo" in response.text
    assert "Otra persona" not in response.text


@pytest.mark.db
def test_panel_de_jefe_sin_ingresantes_dice_que_su_equipo_esta_vacio(
    db_session: Session, cliente_con_base: TestClient
) -> None:
    manager = Person(
        key="panel-test-jefa-sin-equipo",
        name="Jefa sin equipo",
        role="Jefa",
        area="Calidad",
        is_newcomer=False,
        is_manager=True,
    )
    db_session.add(manager)
    db_session.flush()

    response = cliente_con_base.get("/panel", params={"manager_key": manager.key})

    assert response.status_code == 200
    assert "Tu equipo todavía no tiene ingresantes." in response.text
    assert "Cargalos con el seed" not in response.text


@pytest.fixture
def entregadas(db_session: Session) -> dict:
    """Una jefa con una ingresante que entregó dos misiones: una la aprueba el jefe y
    la otra, Mesa de Ayuda."""
    jefa = Person(
        key="panel-dec-jefa", name="Jefa", role="Jefa", area="X", is_newcomer=False, is_manager=True
    )
    ana = Person(
        key="panel-dec-ana",
        name="Ana de prueba",
        role="Analista",
        area="X",
        is_newcomer=True,
        manager_key="panel-dec-jefa",
    )
    del_jefe = _quest("panel-dec-jefe", "Almorzar con Logística")
    de_mesa = QuestRow(
        key="panel-dec-mesa",
        title="Pedir la casilla",
        description="Descripción",
        points=10,
        approver="helpdesk",
        evidence_required="Captura",
    )
    db_session.add_all([jefa, ana, del_jefe, de_mesa])
    db_session.flush()
    assignments = [
        QuestAssignment(person_id=ana.id, quest_id=quest.id, status="submitted")
        for quest in (del_jefe, de_mesa)
    ]
    db_session.add_all(assignments)
    db_session.flush()
    db_session.add(Evidence(assignment_id=assignments[0].id, text="Almorcé con Pablo Sosa."))
    db_session.flush()
    return {"jefe": assignments[0], "mesa": assignments[1]}


def _decidir(
    cliente: TestClient, quest_key: str, decision: str, manager_key: str = "panel-dec-jefa"
):
    return cliente.post(
        "/panel/decision",
        data={
            "manager_key": manager_key,
            "person_key": "panel-dec-ana",
            "quest_key": quest_key,
            "quest": "Almorzar con Logística",
            "decision": decision,
        },
        follow_redirects=False,
    )


@pytest.mark.db
def test_el_jefe_ve_la_evidencia_y_decide_todo_lo_que_espera_aprobacion(
    cliente_con_base: TestClient, entregadas
) -> None:
    html = cliente_con_base.get("/panel", params={"manager_key": "panel-dec-jefa"}).text

    assert "Almorcé con Pablo Sosa." in html
    # La del jefe y la de Mesa de Ayuda, las dos con botones
    assert html.count('value="approved"') == 2
    assert 'name="quest_key" value="panel-dec-mesa"' in html


@pytest.mark.db
def test_el_panel_muestra_por_que_el_agente_pidio_revision(
    db_session: Session, cliente_con_base: TestClient, entregadas
) -> None:
    ana = db_session.scalar(select(Person).where(Person.key == "panel-dec-ana"))
    quest = QuestRow(
        key="panel-dec-agente",
        title="Cuidar la información",
        description="Descripción",
        points=10,
        approver="agent",
        evidence_required="Dos prácticas",
    )
    db_session.add(quest)
    db_session.flush()
    db_session.add(
        QuestAssignment(
            person_id=ana.id,
            quest_id=quest.id,
            status="submitted",
            review_note="No alcanza para decidir.",
        )
    )
    db_session.flush()

    html = cliente_con_base.get("/panel", params={"manager_key": "panel-dec-jefa"}).text

    assert "El agente pidió revisión: No alcanza para decidir." in html
    assert 'name="quest_key" value="panel-dec-agente"' in html


@pytest.mark.db
def test_sin_jefe_el_panel_no_tiene_botones(cliente_con_base: TestClient, entregadas) -> None:
    html = cliente_con_base.get("/panel").text

    assert "Almorcé con Pablo Sosa." in html
    assert "/panel/decision" not in html


@pytest.mark.db
def test_aprobar_desde_el_panel_vuelve_con_el_aviso(
    db_session: Session, cliente_con_base: TestClient, entregadas
) -> None:
    response = _decidir(cliente_con_base, "panel-dec-jefe", "approved")

    assert response.status_code == 303
    assert entregadas["jefe"].status == "approved"
    aviso = cliente_con_base.get(response.headers["location"]).text
    assert "Aprobaste «Almorzar con Logística»." in aviso


@pytest.mark.db
def test_si_no_se_puede_decidir_el_panel_dice_por_que(
    cliente_con_base: TestClient, entregadas
) -> None:
    response = _decidir(cliente_con_base, "panel-dec-mesa", "approved", manager_key="no-existe")

    assert entregadas["mesa"].status == "submitted"
    aviso = cliente_con_base.get(response.headers["location"]).text
    assert "Solo un jefe puede aprobar o rechazar misiones." in aviso
