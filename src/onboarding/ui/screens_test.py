from datetime import UTC, datetime

import pytest

from onboarding.agents.validate_evidence import EvidenceReview
from onboarding.game import MissionError
from onboarding.ui import screens


def test_la_fecha_del_canje_es_la_del_dia_local() -> None:
    # 01:30 UTC del 2 de diciembre son las 22:30 del 1 en Buenos Aires
    assert screens._local_date("2026-12-02T01:30:00+00:00") == "01/12/2026"


def test_de_dia_la_fecha_local_coincide_con_la_de_utc() -> None:
    assert screens._local_date("2026-12-01T15:42:32.140707+00:00") == "01/12/2026"


def test_las_fechas_de_la_ventana_de_transparencia_son_locales() -> None:
    # Lo que viene de la base como datetime en UTC, igual que el historial de canjes
    assert screens._date(datetime(2026, 12, 2, 1, 30, tzinfo=UTC)) == "01/12/2026"


CONFIGURED = object()  # el modelo de la configuración, sin crear un cliente


@pytest.fixture(autouse=True)
def _configured_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(screens, "get_structured_model", lambda: CONFIGURED)


@pytest.fixture
def saved(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Lo que la pantalla le manda a `apply_agent_review`, sin tocar la base."""
    calls: list[tuple] = []
    monkeypatch.setattr(screens, "apply_agent_review", lambda *args: calls.append(args))
    return calls


def test_revisa_con_el_modelo_de_la_configuracion(monkeypatch: pytest.MonkeyPatch, saved) -> None:
    used = []

    def review(text, quest_key, model):
        used.append(model)
        return EvidenceReview(quest_key, "Misión", "approved", "Trae lo pedido.")

    monkeypatch.setattr(screens, "review_evidence", review)

    result = screens._agent_review("ana", "q", "Dos prácticas.")

    assert used == [CONFIGURED]
    assert result == ("approved", "Trae lo pedido.")
    assert saved == [("ana", "q", "approved", "Trae lo pedido.")]


def test_incompleta_guarda_lo_que_falta(monkeypatch: pytest.MonkeyPatch, saved) -> None:
    review = EvidenceReview("q", "Misión", "incomplete", "Le falta algo.", "Contá dos prácticas.")
    monkeypatch.setattr(screens, "review_evidence", lambda *args: review)

    result = screens._agent_review("ana", "q", "Leí la guía.")

    assert result == ("incomplete", "Contá dos prácticas.")
    assert saved == [("ana", "q", "incomplete", "Contá dos prácticas.")]


def test_si_el_modelo_falla_queda_para_el_jefe_con_la_nota(
    monkeypatch: pytest.MonkeyPatch, saved
) -> None:
    def broken(*args):
        raise RuntimeError("sin red")

    monkeypatch.setattr(screens, "review_evidence", broken)

    result = screens._agent_review("ana", "q", "Hice algo.")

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
        screens._agent_review("ana", "q", "Dos prácticas.")
