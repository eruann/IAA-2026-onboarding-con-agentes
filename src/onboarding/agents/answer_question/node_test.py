import pytest
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel

from onboarding.agents.answer_question import NODE, make_answer_question
from onboarding.agents.answer_question import node as node_module
from onboarding.agents.common import Models
from onboarding.knowledge import Expert, RetrievedChunk
from onboarding.llm import OUTPUT_TOKENS

CHUNK = RetrievedChunk(
    text="Toda compra se pide por el formulario interno y la aprueba el jefe de área.",
    document="compras.md",
    section="Pedido de compra",
    score=0.8,
)

VALID = {
    "respuesta": "La pedís con el formulario interno y la aprueba tu jefe.",
    "cita": "Toda compra se pide por el formulario interno",
    "documento": "compras.md",
    "seccion": "Pedido de compra",
    "sin_respaldo": False,
}

ROMINA = Expert(
    name="Romina Castro", position="Jefa de Compras", organization="Farmalog Sur", internal=True
)


@pytest.fixture
def fake_retrieve(monkeypatch):
    def _set(chunks: list[RetrievedChunk]):
        monkeypatch.setattr(node_module, "retrieve", lambda query, k=3: chunks)

    return _set


@pytest.fixture
def fake_who_knows(monkeypatch):
    """Reemplaza `who_knows_about`; devuelve la lista de llamadas para mirarlas."""

    def _set(experts: list[Expert]) -> list[dict]:
        calls: list[dict] = []

        def who_knows_about(topic, limit=3, model=None, detailed=False):
            calls.append({"topic": topic, "model": model, "detailed": detailed})
            return experts

        monkeypatch.setattr(node_module, "who_knows_about", who_knows_about)
        return calls

    return _set


def test_cita_valida_responde_con_esa_sola_fuente(structured_llm, fake_retrieve) -> None:
    other = RetrievedChunk("La casilla se pide al interno 100.", "mesa-de-ayuda.md", "Alta", 0.5)
    fake_retrieve([CHUNK, other])
    model = structured_llm(VALID)
    node = make_answer_question(Models.same(model))

    result = node(
        {
            "input": "¿Cómo pido una compra?",
            "actor_name": "Ana",
            "messages": [HumanMessage("Hola"), AIMessage("Hola, ¿en qué te ayudo?")],
        }
    )

    assert result == {
        "output": "La pedís con el formulario interno y la aprueba tu jefe.\n\n"
        "(Fuente: compras.md § Pedido de compra)",
        "citations": ["compras.md § Pedido de compra"],
        "referred_to": None,
    }
    system, *rest = model.seen
    assert system.content.startswith(NODE.prompt.read_text(encoding="utf-8").strip())
    assert '<fragmento documento="compras.md" seccion="Pedido de compra">' in system.content
    assert "La persona se llama Ana" in system.content
    assert [m.content for m in rest] == [
        "Hola",
        "Hola, ¿en qué te ayudo?",
        "¿Cómo pido una compra?",
    ]


def test_cita_que_no_esta_en_el_fragmento_deriva(
    structured_llm, fake_retrieve, fake_who_knows
) -> None:
    fake_retrieve([CHUNK])
    fake_who_knows([ROMINA])
    invented = {**VALID, "cita": "Las compras se piden por mail a Administración"}
    node = make_answer_question(Models.same(structured_llm(invented)))

    result = node({"input": "¿Cómo pido una compra?"})

    assert result["citations"] == []
    assert result["referred_to"] == "Romina Castro"


def test_cita_de_un_documento_que_no_se_trajo_deriva(
    structured_llm, fake_retrieve, fake_who_knows
) -> None:
    fake_retrieve([CHUNK])
    fake_who_knows([ROMINA])
    node = make_answer_question(Models.same(structured_llm({**VALID, "documento": "otro.md"})))

    result = node({"input": "¿Cómo pido una compra?"})

    assert result["referred_to"] == "Romina Castro"


def test_el_modelo_dice_sin_respaldo_y_deriva(
    structured_llm, fake_retrieve, fake_who_knows
) -> None:
    fake_retrieve([CHUNK])
    fake_who_knows([ROMINA])
    empty = {"respuesta": "", "cita": "", "documento": "", "seccion": "", "sin_respaldo": True}
    node = make_answer_question(Models.same(structured_llm(empty)))

    result = node({"input": "¿Puedo traer a mi mascota?"})

    assert result["citations"] == []
    assert result["referred_to"] == "Romina Castro"


def test_sin_fragmentos_deriva_sin_llamar_al_modelo(
    structured_llm, fake_retrieve, fake_who_knows
) -> None:
    fake_retrieve([])
    fake_who_knows([ROMINA])
    model = structured_llm(VALID)
    node = make_answer_question(Models.same(model))

    result = node({"input": "¿Puedo traer a mi mascota?"})

    assert model.seen == []
    assert result["referred_to"] == "Romina Castro"


def test_deriva_con_el_modelo_estructurado_y_la_ficha(
    structured_llm, fake_retrieve, fake_who_knows
) -> None:
    fake_retrieve([])
    calls = fake_who_knows([ROMINA])
    main, structured = structured_llm(None), structured_llm(None)
    node = make_answer_question(Models(main, structured))

    node({"input": "¿Puedo traer a mi mascota?"})

    assert calls == [{"topic": "¿Puedo traer a mi mascota?", "model": structured, "detailed": True}]


def test_persona_por_tema_cercano_dice_cual(structured_llm, fake_retrieve, fake_who_knows) -> None:
    fake_retrieve([])
    fake_who_knows([Expert(**{**ROMINA.__dict__, "nearby": True, "about": "proveedores"})])
    node = make_answer_question(Models.same(structured_llm(None)))

    result = node({"input": "¿Cómo pido una compra?"})

    assert result == {
        "output": "No encontré «Cómo pido una compra» en la documentación. "
        "Lo más cercano que sabe la gente: **proveedores**. "
        "Preguntale a **Romina Castro** (Jefa de Compras, Farmalog Sur).",
        "citations": [],
        "referred_to": "Romina Castro",
    }


def test_persona_por_palabras_deriva_directo(structured_llm, fake_retrieve, fake_who_knows) -> None:
    fake_retrieve([])
    fake_who_knows([ROMINA])
    node = make_answer_question(Models.same(structured_llm(None)))

    result = node({"input": "¿Cómo pido una compra?"})

    assert result["output"] == (
        "No encontré «Cómo pido una compra» en la documentación. "
        "Preguntale a **Romina Castro** (Jefa de Compras, Farmalog Sur)."
    )


def test_sin_nadie_a_quien_derivar_no_nombra_a_nadie(
    structured_llm, fake_retrieve, fake_who_knows
) -> None:
    fake_retrieve([])
    fake_who_knows([])
    node = make_answer_question(Models.same(structured_llm(None)))

    result = node({"input": "¿Puedo traer a mi mascota?"})

    assert result == {
        "output": "No encontré «Puedo traer a mi mascota» en la documentación. "
        "Tampoco sé quién sabe del tema: probá con tu jefe o con RRHH.",
        "citations": [],
        "referred_to": None,
    }


def test_con_un_modelo_sin_salida_estructurada_deriva_por_palabras(
    fake_llm, fake_retrieve, monkeypatch
) -> None:
    fake_retrieve([CHUNK])
    calls = []

    def who_knows_about(topic, limit=3, model=None, detailed=False):
        calls.append(model)
        if model is not None:
            raise NotImplementedError
        return [ROMINA]

    monkeypatch.setattr(node_module, "who_knows_about", who_knows_about)
    node = make_answer_question(Models.same(fake_llm))

    result = node({"input": "¿Cómo pido una compra?"})

    assert calls == [fake_llm, None]
    assert result["referred_to"] == "Romina Castro"


class LengthFinishReasonError(Exception):
    """Con el mismo nombre que el de OpenAI: el reintento lo reconoce por el nombre."""


class _ModeloQueRazona(BaseModel):
    """Con el tope de get_chat_model (1024) gasta todo pensando y no le entra el JSON;
    con lugar, responde. Anota cada tope que usó."""

    max_tokens: int = 1024
    topes: list[int] = []

    def with_structured_output(self, schema: dict, method: str) -> "_ModeloQueRazona":
        return self

    def invoke(self, messages: list) -> dict:
        self.topes.append(self.max_tokens)
        if self.max_tokens < OUTPUT_TOKENS:
            raise LengthFinishReasonError("no entró")
        return VALID


def test_si_el_modelo_razona_y_no_le_entra_reintenta_con_mas_lugar(fake_retrieve) -> None:
    fake_retrieve([CHUNK])
    model = _ModeloQueRazona()

    result = make_answer_question(Models.same(model))({"input": "¿Cómo pido una compra?"})

    assert result["citations"] == ["compras.md § Pedido de compra"]
    assert model.topes == [1024, OUTPUT_TOKENS]
