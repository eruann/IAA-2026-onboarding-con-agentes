"""El coordinador se prueba sin red: con un modelo de salida fija se prueba lo que
hace el código con lo que dice el modelo (la tabla y los límites), y con el fake y
uno que falla, el plan B. Qué tan bien clasifica un modelo real se mide en el taller
(«Medir el coordinador»), con eval/routing_messages.yaml."""

from typing import get_args

import pytest
import yaml
from langchain_core.messages import AIMessage, HumanMessage

from onboarding.agents.routing import (
    DEFAULT_NODE,
    KIND_NODES,
    SCREEN_KINDS,
    Kind,
    _schema,
    classify,
)
from onboarding.agents.state import Intent, Screen
from onboarding.paths import EVAL_DIR


def test_cada_cosa_que_puede_querer_la_persona_tiene_su_nodo() -> None:
    assert set(KIND_NODES) == set(get_args(Kind))
    assert set(KIND_NODES.values()) <= set(get_args(Intent))
    assert set(SCREEN_KINDS) == set(get_args(Screen))


def test_cada_pantalla_ofrece_solo_lo_que_se_puede_pedir_desde_ahi() -> None:
    employee = _schema(SCREEN_KINDS["employee"])["properties"]["kind"]["enum"]
    manager = _schema(SCREEN_KINDS["manager"])["properties"]["kind"]["enum"]

    assert "evidence" in employee and "new_quest" not in employee
    assert "new_quest" in manager and "evidence" not in manager


@pytest.mark.parametrize(
    ("kind", "screen", "text", "node"),
    [
        ("company_question", "employee", "¿Cómo pido vacaciones?", "answer_question"),
        ("who_knows", "employee", "¿Quién sabe de Excel?", "extract_knowledge"),
        ("evidence", "employee", "Ya tuve la reunión con Marcela.", "validate_evidence"),
        ("new_quest", "manager", "Armame una misión para Tesorería.", "generate_quest"),
        ("sensitive", "employee", "¿Cuánto cobra Marcela?", "answer_question"),
    ],
)
def test_lo_que_dice_el_modelo_va_a_su_nodo(structured_llm, kind, screen, text, node) -> None:
    decision = classify(text, screen, model=structured_llm({"kind": kind, "reason": "porque sí"}))

    assert (decision.node, decision.kind, decision.reason) == (node, kind, "porque sí")


def test_quien_sabe_sin_signo_de_pregunta_no_va_al_grafo(structured_llm) -> None:
    # extract_knowledge sin "?" extrae del texto y escribe en el grafo
    model = structured_llm({"kind": "who_knows", "reason": "pide a quién recurrir."})

    decision = classify("decime quién sabe de retenciones", "employee", model=model)

    assert decision.node == "answer_question"
    assert decision.reason.endswith("Sin «?», va a responder preguntas.")


def test_lo_que_no_vale_en_la_pantalla_va_a_responder(structured_llm) -> None:
    # Un modelo que no respeta el enum: el Empleado no arma misiones
    model = structured_llm({"kind": "new_quest", "reason": "pide una misión"})

    decision = classify("Armame una misión", "employee", model=model)

    assert (decision.node, decision.kind) == ("answer_question", None)
    assert "new_quest" in decision.reason


def test_sin_pantalla_vale_cualquier_cosa(structured_llm) -> None:
    model = structured_llm({"kind": "new_quest", "reason": "pide una misión"})

    assert classify("Armame una misión", model=model).node == "generate_quest"


def test_le_pasa_al_modelo_la_pantalla_y_la_conversacion(structured_llm) -> None:
    model = structured_llm({"kind": "who_knows", "reason": "x"})
    history = [HumanMessage("¿Cómo se carga una excursión?"), AIMessage("En Sigma.")]

    classify("¿Y quién sabe de eso?", "manager", history, model)

    system, question = model.seen
    assert "la pantalla del Jefe" in system.content
    assert question.content == (
        "<conversacion>\nPersona: ¿Cómo se carga una excursión?\nAsistente: En Sigma.\n"
        "</conversacion>\n\n<mensaje>\n¿Y quién sabe de eso?\n</mensaje>"
    )


def test_con_el_fake_va_a_responder_preguntas(fake_llm) -> None:
    # FakeListChatModel no sabe dar salida estructurada
    decision = classify("¿Quién sabe de Excel?", "employee", model=fake_llm)

    assert (decision.node, decision.kind) == (DEFAULT_NODE, None)
    assert "salida estructurada" in decision.reason


class _DownModel:
    """Sabe dar salida estructurada, pero el proveedor no responde (un 429, sin red)."""

    def with_structured_output(self, schema: dict, method: str) -> "_DownModel":
        return self

    def invoke(self, messages: list) -> dict:
        raise RuntimeError("429 Too Many Requests")


def test_si_falla_el_modelo_el_mensaje_igual_se_responde() -> None:
    decision = classify("¿Quién sabe de Excel?", "employee", model=_DownModel())

    assert (decision.node, decision.kind) == (DEFAULT_NODE, None)
    assert "Falló el modelo" in decision.reason


def test_una_respuesta_rota_va_a_responder(structured_llm) -> None:
    assert classify("hola", "employee", model=structured_llm(None)).node == DEFAULT_NODE


def test_un_mensaje_vacio_no_llama_al_modelo(failing_llm) -> None:
    decision = classify("   ", "employee", model=failing_llm)

    assert decision.reason == "El mensaje está vacío."


def test_el_set_de_mensajes_es_valido() -> None:
    # Cada caso tiene un nodo esperado al que el coordinador puede llegar desde su
    # pantalla (sin "?" no hay grafo, pero answer_question siempre se puede)
    cases = yaml.safe_load((EVAL_DIR / "routing_messages.yaml").read_text(encoding="utf-8"))

    assert len(cases) >= 25
    assert len({case["id"] for case in cases}) == len(cases)
    for case in cases:
        reachable = {KIND_NODES[kind] for kind in SCREEN_KINDS[case["screen"]]}
        assert case["expected"] in reachable, case["id"]
        assert case["message"].strip(), case["id"]
        for who, text in case.get("history", []):
            assert who in ("user", "assistant") and text, case["id"]
