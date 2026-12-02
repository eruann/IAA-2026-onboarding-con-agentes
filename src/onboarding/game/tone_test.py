import re

import pytest

from onboarding.config import Settings
from onboarding.game import tone as tone_module
from onboarding.game.tone import TEXTS, Tone, current_tone, tone_text


def test_los_tres_tonos_tienen_los_mismos_textos() -> None:
    keys = {name: set(texts) for name, texts in TEXTS.items()}

    assert set(TEXTS) == set(Tone)
    assert all(found == keys[Tone.BALANCED] for found in keys.values())


def test_los_tres_tonos_piden_los_mismos_campos() -> None:
    # Si un tono pide {earned} y otro no, la pantalla puede romperse en uno solo
    for key in TEXTS[Tone.BALANCED]:
        fields = {tone: set(re.findall(r"{(\w+)}", TEXTS[tone][key])) for tone in Tone}
        assert len(set(map(frozenset, fields.values()))) == 1, key


def test_el_texto_se_completa_con_los_valores() -> None:
    text = tone_text("points", Tone.PLAYFUL, earned=40, available=10)

    assert text == "⭐ 40 puntos · 🎁 10 para canjear"


@pytest.mark.parametrize("name", ["serious", "balanced", "playful"])
def test_el_tono_sale_de_la_configuracion(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tone_module, "get_settings", lambda: Settings(tone=name))

    assert current_tone() == Tone(name)
    assert tone_text("board_title") == TEXTS[Tone(name)]["board_title"]


def test_el_aviso_de_incompleta_lleva_lo_que_falta_en_todos_los_tonos() -> None:
    for tone in Tone:
        assert "Contá dos prácticas." in tone_text("incomplete", tone, note="Contá dos prácticas.")
