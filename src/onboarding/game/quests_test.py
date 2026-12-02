from pathlib import Path

import pytest

from onboarding import paths
from onboarding.game.quests import (
    QUEST_FIELDS,
    REVIEW_COLUMNS,
    approver_label,
    check_quests,
    field_problems,
    is_positive_int,
    quests_in_data,
    review_rows,
)

QUEST = {
    "key": "a",
    "title": "Misión a",
    "description": "Algo",
    "points": 10,
    "approver": "manager",
    "evidence_required": "Una prueba",
}


def test_una_mision_bien_armada_no_tiene_problemas() -> None:
    assert check_quests([QUEST]) == [[]]


def test_marca_campos_puntos_aprobador_y_keys_repetidas() -> None:
    bad = {**QUEST, "points": 0, "approver": "jefe", "extra": 1}
    del bad["title"]

    problems = check_quests([bad], existing_keys={"a"})[0]

    assert "falta title" in problems
    assert "extra no se usa" in problems
    assert "key repetida" in problems
    assert "points tiene que ser un entero mayor que cero" in problems
    assert "approver tiene que ser manager, position, agent" in problems


def test_las_ayudas_de_las_reglas() -> None:
    seen: set = set()
    assert field_problems({"key": "x"}, ("key",), seen) == []
    assert field_problems({"key": "x"}, ("key",), seen) == ["key repetida"]
    assert is_positive_int(3) and not is_positive_int(0) and not is_positive_int(True)
    assert QUEST_FIELDS == tuple(QUEST)


def test_approver_position_va_solo_con_approver_position() -> None:
    sin_puesto = {**QUEST, "approver": "position"}
    con_puesto = {**QUEST, "key": "b", "approver": "position", "approver_position": "P1"}
    puesto_de_mas = {**QUEST, "key": "c", "approver_position": "P1"}

    problems = check_quests([sin_puesto, con_puesto, puesto_de_mas])

    assert problems[0] == ["approver position necesita approver_position (el puesto)"]
    assert problems[1] == []
    assert problems[2] == ["approver_position solo va con approver position"]


def test_contact_position_es_opcional_y_va_con_cualquier_approver() -> None:
    con_contacto = [
        {**QUEST, "contact_position": "P1"},
        {**QUEST, "key": "b", "approver": "agent", "contact_position": "P1"},
    ]

    assert check_quests(con_contacto) == [[], []]


def test_quien_aprueba_dicho_para_el_ingresante(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path)
    (tmp_path / "positions.yaml").write_text(
        "- key: P1\n  title: Referente de Mesa de Ayuda\n  area: Sistemas\n", encoding="utf-8"
    )

    assert approver_label(QUEST) == "tu jefe"
    assert approver_label({**QUEST, "approver": "agent"}) == "el agente"
    assert approver_label({"approver": "position", "approver_position": "P1"}) == (
        "Referente de Mesa de Ayuda"
    )
    assert approver_label({"approver": "position", "approver_position": "P9"}) == (
        "la persona a cargo de ese puesto"
    )


def test_lee_las_misiones_de_data(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path)
    with pytest.raises(FileNotFoundError, match="quests.yaml"):
        quests_in_data()
    (tmp_path / "quests.yaml").write_text("- key: a\n", encoding="utf-8")
    assert quests_in_data() == [{"key": "a"}]


def test_la_revision_da_una_fila_por_mision_con_lo_que_no_cierra() -> None:
    quests = [
        {"key": "a", "title": "A", "points": 10, "approver": "manager"},
        {"key": "b", "title": "B", "points": 0, "approver": "manager"},
    ]

    rows = review_rows(quests)

    assert len(rows[0]) == len(REVIEW_COLUMNS)
    assert rows[0][:4] == ("a", "A", 10, "manager")
    assert "falta description" in rows[0][4]
    assert "points tiene que ser un entero mayor que cero" in rows[1][4]
