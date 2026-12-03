import pytest
from pydantic import BaseModel

from onboarding.config import Settings
from onboarding.llm import OUTPUT_TOKENS, get_chat_model, invoke_structured, with_output_room


class _Modelo(BaseModel):
    max_tokens: int | None = None


def test_con_tope_chico_le_da_lugar_para_razonar() -> None:
    modelo = _Modelo(max_tokens=1024)

    assert with_output_room(modelo).max_tokens == OUTPUT_TOKENS
    assert modelo.max_tokens == 1024  # el de los demás no cambia


def test_con_tope_grande_o_sin_tope_queda_como_esta() -> None:
    assert with_output_room(_Modelo(max_tokens=16000)).max_tokens == 16000
    assert with_output_room(_Modelo()).max_tokens is None


def test_el_modelo_de_openrouter_recibe_el_lugar() -> None:
    modelo = get_chat_model(Settings(llm_provider="openrouter", openrouter_api_key="sk-test"))

    assert with_output_room(modelo).max_tokens == OUTPUT_TOKENS


class LengthFinishReasonError(Exception):
    """Con el mismo nombre que el de OpenAI: el reintento lo reconoce por el nombre."""


class _ModeloQueSeCorta(BaseModel):
    """Falla por largo con tope chico; con lugar, responde. Anota cada tope que usó."""

    max_tokens: int = 1024
    error: type[Exception] = LengthFinishReasonError
    topes: list[int] = []

    def with_structured_output(self, schema: dict, method: str) -> "_ModeloQueSeCorta":
        return self

    def invoke(self, messages: list) -> dict:
        self.topes.append(self.max_tokens)
        if self.max_tokens < OUTPUT_TOKENS:
            raise self.error("no entró")
        return {"ok": True}


def test_si_no_entra_reintenta_una_vez_con_mas_lugar() -> None:
    modelo = _ModeloQueSeCorta()

    assert invoke_structured(modelo, {}, []) == {"ok": True}
    assert modelo.topes == [1024, OUTPUT_TOKENS]


def test_si_entra_no_reintenta() -> None:
    modelo = _ModeloQueSeCorta(max_tokens=OUTPUT_TOKENS)

    assert invoke_structured(modelo, {}, []) == {"ok": True}
    assert modelo.topes == [OUTPUT_TOKENS]


def test_otro_error_no_se_reintenta() -> None:
    modelo = _ModeloQueSeCorta(error=ValueError)

    with pytest.raises(ValueError):
        invoke_structured(modelo, {}, [])
    assert modelo.topes == [1024]


def test_el_proveedor_fake_no_sabe_devolver_datos_con_forma_fija() -> None:
    with pytest.raises(NotImplementedError):
        invoke_structured(get_chat_model(Settings(llm_provider="fake")), {}, [])
