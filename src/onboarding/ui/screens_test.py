import pytest

from onboarding.agents.validate_evidence import EvidenceReview
from onboarding.game import MissionError
from onboarding.llm import ModelOption
from onboarding.ui import screens

OPTION = ModelOption("fake", "fake", "fake")


def test_la_fecha_del_canje_es_la_del_dia_local() -> None:
    # 01:30 UTC del 2 de diciembre son las 22:30 del 1 en Buenos Aires
    assert screens._local_date("2026-12-02T01:30:00+00:00") == "01/12/2026"


def test_de_dia_la_fecha_local_coincide_con_la_de_utc() -> None:
    assert screens._local_date("2026-12-01T15:42:32.140707+00:00") == "01/12/2026"


@pytest.fixture
def saved(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Lo que la pantalla le manda a `apply_agent_review`, sin tocar la base."""
    calls: list[tuple] = []
    monkeypatch.setattr(screens, "apply_agent_review", lambda *args: calls.append(args))
    return calls


def test_incompleta_guarda_lo_que_falta(monkeypatch: pytest.MonkeyPatch, saved) -> None:
    review = EvidenceReview("q", "Misión", "incomplete", "Le falta algo.", "Contá dos prácticas.")
    monkeypatch.setattr(screens, "review_evidence", lambda *args: review)

    result = screens._agent_review("ana", "q", "Leí la guía.", OPTION)

    assert result == ("incomplete", "Contá dos prácticas.")
    assert saved == [("ana", "q", "incomplete", "Contá dos prácticas.")]


def test_si_el_modelo_falla_queda_para_el_jefe_con_la_nota(
    monkeypatch: pytest.MonkeyPatch, saved
) -> None:
    def broken(*args):
        raise RuntimeError("sin red")

    monkeypatch.setattr(screens, "review_evidence", broken)

    result = screens._agent_review("ana", "q", "Hice algo.", OPTION)

    assert result == ("needs_review", screens.AGENT_FAILED_NOTE)
    assert saved == [("ana", "q", "needs_review", screens.AGENT_FAILED_NOTE)]


def test_si_el_jefe_ya_decidio_avisa_en_vez_de_tragarselo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    review = EvidenceReview("q", "Misión", "approved", "Trae lo pedido.")
    monkeypatch.setattr(screens, "review_evidence", lambda *args: review)

    def already_decided(*args):
        raise MissionError("«Misión» no está esperando aprobación.")

    monkeypatch.setattr(screens, "apply_agent_review", already_decided)

    with pytest.raises(MissionError, match="no está esperando aprobación"):
        screens._agent_review("ana", "q", "Dos prácticas.", OPTION)
