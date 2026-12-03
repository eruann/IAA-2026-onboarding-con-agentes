import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from onboarding.game.models import Person, QuestAssignment, QuestRow
from onboarding.knowledge.rag.models import Chunk, Document
from onboarding.seed import seed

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
