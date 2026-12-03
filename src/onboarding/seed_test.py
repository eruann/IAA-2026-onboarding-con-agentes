import pytest
import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from onboarding.game.models import Person, QuestAssignment, QuestRow
from onboarding.knowledge import load_graph, who_knows_about
from onboarding.knowledge.rag.models import Chunk, Document
from onboarding.seed import GRAPH_SEED, graph_seed_triples, seed, seed_graph

QUESTS_YAML = (
    "- key: seed-test-quest\n"
    "  title: Misión de prueba\n"
    "  description: Descripción\n"
    "  points: 10\n"
    "  approver: manager\n"
    "  evidence_required: Confirmación\n"
)


def _people_yaml(name: str) -> str:
    return (
        "- key: seed-test-ingresante\n"
        f"  name: {name}\n"
        "  position: seed-test-puesto\n"
        "  is_newcomer: true\n"
    )


POSITIONS_YAML = "- key: seed-test-puesto\n  title: Analista\n  area: Pruebas\n"


@pytest.fixture(autouse=True)
def separate_graph(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """El grafo informal va a un JSON aparte: el seed no escribe en las tablas reales."""
    path = tmp_path / "informal_network.json"
    monkeypatch.setattr("onboarding.knowledge.informal_network.store.GRAPH_PATH", path)
    return path


@pytest.fixture
def data_dir(tmp_path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "people.yaml").write_text(_people_yaml("Ingresante seed test"), encoding="utf-8")
    (tmp_path / "positions.yaml").write_text(POSITIONS_YAML, encoding="utf-8")
    (tmp_path / "quests.yaml").write_text(QUESTS_YAML, encoding="utf-8")
    (tmp_path / "rewards.yaml").write_text("[]\n", encoding="utf-8")
    monkeypatch.setattr("onboarding.paths.DATA_DIR", tmp_path)
    return tmp_path


def _assignments(session: Session, person: Person) -> int:
    # Solo la misión de prueba: la base local puede traer otras de un seed anterior,
    # y el seed asigna a cada ingresante todas las misiones de la base
    return session.scalar(
        select(func.count(QuestAssignment.id))
        .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
        .where(QuestAssignment.person_id == person.id, QuestRow.key == "seed-test-quest")
    )


@pytest.mark.db
def test_seed_carga_datos_de_juego_sin_duplicar(db_session: Session, data_dir) -> None:
    seed(with_corpus=False, session=db_session)
    seed(with_corpus=False, session=db_session)

    person = db_session.scalar(select(Person).where(Person.key == "seed-test-ingresante"))
    quest = db_session.scalar(select(QuestRow).where(QuestRow.key == "seed-test-quest"))
    assert person is not None
    assert quest is not None
    assert person.name == "Ingresante seed test"
    assert (person.position.key, person.position.title) == ("seed-test-puesto", "Analista")
    assert _assignments(db_session, person) == 1


@pytest.mark.db
def test_seed_corrige_el_nombre_sin_crear_otra_persona(db_session: Session, data_dir) -> None:
    seed(with_corpus=False, session=db_session)
    (data_dir / "people.yaml").write_text(_people_yaml("Nombre corregido"), encoding="utf-8")

    seed(with_corpus=False, session=db_session)

    people = db_session.scalars(select(Person).where(Person.key == "seed-test-ingresante")).all()
    assert [person.name for person in people] == ["Nombre corregido"]
    assert _assignments(db_session, people[0]) == 1


@pytest.mark.db
@pytest.mark.llm  # ingesta el corpus real con el modelo de embeddings real
def test_seed_tambien_ingesta_el_corpus_si_se_pide(db_session: Session, data_dir) -> None:
    seed(with_corpus=True, session=db_session)

    assert db_session.scalar(select(Person).where(Person.key == "seed-test-ingresante"))
    assert db_session.scalar(select(Document)) is not None
    assert db_session.scalar(select(Chunk)) is not None


@pytest.mark.db
def test_el_seed_avisa_las_misiones_mal_armadas_y_sigue(
    db_session: Session, data_dir, caplog: pytest.LogCaptureFixture
) -> None:
    (data_dir / "quests.yaml").write_text(
        QUESTS_YAML.replace("points: 10", "points: 0"), encoding="utf-8"
    )

    seed(with_corpus=False, session=db_session)

    assert "Misión seed-test-quest: points tiene que ser un entero mayor que cero" in caplog.text
    assert db_session.scalar(select(QuestRow).where(QuestRow.key == "seed-test-quest"))


@pytest.mark.db
def test_el_seed_avisa_si_una_mision_apunta_a_un_puesto_vacante(
    db_session: Session, data_dir, caplog: pytest.LogCaptureFixture
) -> None:
    (data_dir / "positions.yaml").write_text(
        POSITIONS_YAML + "- key: seed-test-vacante\n  title: Mesa\n  area: Pruebas\n",
        encoding="utf-8",
    )
    (data_dir / "quests.yaml").write_text(
        QUESTS_YAML.replace(
            "approver: manager", "approver: position\n  approver_position: seed-test-vacante"
        ),
        encoding="utf-8",
    )

    seed(with_corpus=False, session=db_session)

    assert "el puesto seed-test-vacante está vacante" in caplog.text
    quest = db_session.scalar(select(QuestRow).where(QuestRow.key == "seed-test-quest"))
    assert quest.approver == "position" and quest.approver_position_id is not None


SMALL_TRUTH = {
    "nodes": [
        {"key": "ana-ruiz", "type": "person", "name": "Ana Ruiz"},
        {"key": "elena-funes", "type": "person", "name": "Elena Funes", "organization": "Banco"},
        {"key": "banco", "type": "organization", "name": "Banco"},
        {"key": "eco", "type": "topic", "name": "Eco de la sala chica"},
    ],
    "edges": [
        {
            "source": "ana-ruiz",
            "relation": ["knows_about", "owns_process"],
            "target": "eco",
            "criticality": "high",
            "exclusive": True,
            "said_in": {"c01": "Ana Ruiz es la única que saca el eco", "c02": "otra frase"},
        },
        {
            "source": "elena-funes",
            "relation": "belongs_to",
            "target": "banco",
            "criticality": None,
            "said_in": {"c03": "Elena Funes, del Banco"},
        },
    ],
}


def test_graph_seed_triples_arma_cada_relacion_con_su_primera_frase() -> None:
    eco, bank = graph_seed_triples(SMALL_TRUTH)

    assert (eco.subject, eco.relation, eco.object) == (
        "Ana Ruiz",
        "knows_about",  # de las alternativas, la primera
        "Eco de la sala chica",
    )
    assert eco.evidence == "Ana Ruiz es la única que saca el eco"
    assert (eco.criticality, eco.exclusive, eco.subject_organization) == ("high", True, "")
    # belongs_to no trae criticidad; la persona de afuera lleva su organización
    assert (bank.relation, bank.criticality, bank.subject_organization) == (
        "belongs_to",
        "low",
        "Banco",
    )


def test_seed_graph_guarda_baja_confirmada_y_alta_pendiente(tmp_path) -> None:
    path = tmp_path / "truth.yaml"
    path.write_text(yaml.safe_dump(SMALL_TRUTH, allow_unicode=True), encoding="utf-8")

    assert seed_graph(path) == "Grafo informal: 2 nuevas."

    statuses = {e["relation"]: e["status"] for e in load_graph()["edges"]}
    assert statuses == {"knows_about": 0, "belongs_to": 1}


def test_seed_graph_sin_archivo_avisa_y_no_guarda_nada(tmp_path) -> None:
    assert "el grafo informal no se siembra" in seed_graph(tmp_path / "no-esta.yaml")
    assert load_graph()["edges"] == []


def test_seed_graph_siembra_el_grafo_esperado_sin_duplicar() -> None:
    truth = yaml.safe_load(GRAPH_SEED.read_text(encoding="utf-8"))
    seed_graph()
    first = load_graph()

    relations = [e for e in first["edges"] if e["relation"] not in ("contradicts",)]
    assert len(relations) == len(truth["edges"])
    phrases = {phrase for edge in truth["edges"] for phrase in edge["said_in"].values()}
    assert all(e["evidence"] in phrases for e in relations)

    assert seed_graph() == f"Grafo informal: {len(truth['edges'])} ya estaban."
    assert load_graph() == first


def test_con_el_grafo_sembrado_who_knows_about_encuentra_a_quien_derivar() -> None:
    seed_graph()

    assert who_knows_about("eco")[0] == "Lucía Paredes"
    assert who_knows_about("burlete")[0] == "Daniela Foglia"


@pytest.mark.db
def test_el_seed_siembra_el_grafo_salvo_que_se_pida_sin_grafo(
    db_session: Session, data_dir
) -> None:
    seed(with_corpus=False, with_graph=False, session=db_session)
    assert load_graph()["edges"] == []

    seed(with_corpus=False, session=db_session)
    assert load_graph()["edges"]
