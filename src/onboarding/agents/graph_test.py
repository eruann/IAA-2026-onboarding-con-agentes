"""El grafo se prueba con un modelo fake: sin red y determinístico.

Lo que se testea acá es el cableado (que cada intención llegue a su nodo), no la
calidad de la respuesta del modelo. Eso se mide en eval/.
"""

import ast
import typing
from pathlib import Path

import pytest
from langchain_core.language_models import FakeListChatModel

from onboarding.agents import build_graph
from onboarding.agents import graph as graph_module
from onboarding.agents.graph import NODES
from onboarding.agents.state import Intent


# recorrido: tests-grafo
@pytest.mark.usefixtures("no_knowledge")
def test_grafo_responde_pregunta_con_modelo_fake(fake_llm: FakeListChatModel) -> None:
    graph = build_graph(fake_llm)

    result = graph.invoke({"intent": "answer_question", "input": "¿cómo pido una compra?"})

    # El fake no sabe dar una respuesta con cita: answer_question deriva
    assert result["output"].startswith("No encontré «cómo pido una compra»")


@pytest.mark.usefixtures("no_knowledge")
def test_grafo_sin_intent_va_a_responder_pregunta(fake_llm: FakeListChatModel) -> None:
    graph = build_graph(fake_llm)

    result = graph.invoke({"input": "hola"})

    assert result["output"].startswith("No encontré «hola»")


def test_sin_intent_decide_el_coordinador_con_la_pantalla(fake_llm, structured_llm) -> None:
    structured = structured_llm({"kind": "new_quest", "reason": "pide una misión"})
    graph = build_graph(fake_llm, structured)

    result = graph.invoke({"input": "Armame una misión para Tesorería", "screen": "manager"})

    # generate_quest conversa con el modelo principal (el fake)
    assert result["output"] == "respuesta de prueba"


@pytest.mark.usefixtures("no_knowledge")
def test_el_intent_de_quien_llama_gana_sobre_el_coordinador(fake_llm, structured_llm) -> None:
    # Los talleres eligen el nodo: el coordinador no clasifica
    structured = structured_llm({"kind": "new_quest", "reason": "pide una misión"})
    graph = build_graph(fake_llm, structured)

    result = graph.invoke({"intent": "answer_question", "input": "Armame una misión"})

    assert result["output"].startswith("No encontré «Armame una misión»")


# extract_knowledge no va acá: necesita un modelo con salida estructurada, que el
# fake no tiene. Lo prueba su propio test (agents/extract_knowledge/node_test.py).
@pytest.mark.parametrize("intent", ["generate_quest", "answer_question", "validate_evidence"])
@pytest.mark.usefixtures("no_knowledge")
def test_cada_intencion_llega_a_su_nodo(intent: str, fake_llm) -> None:
    graph = build_graph(fake_llm)

    result = graph.invoke({"intent": intent, "input": "texto"})

    assert result["output"]


def test_cada_agente_esta_una_vez_y_coincide_con_intent() -> None:
    names = [node.name for node in NODES]

    assert sorted(names) == sorted(typing.get_args(Intent))
    assert len(names) == len(set(names))


def test_cada_agente_tiene_su_carpeta_con_la_misma_forma() -> None:
    folder = Path(graph_module.__file__).parent
    for node in NODES:
        files = {path.name for path in (folder / node.name).iterdir()}
        # Lo de producto; los archivos del taller los revisa workshop_test.py
        expected = {"__init__.py", "node.py", "node_test.py", "prompt.md"}
        assert expected <= files, f"a {node.name} le falta {sorted(expected - files)}"
        # El prompt va al lado del código
        assert node.prompt == folder / node.name / "prompt.md"
        assert node.prompt.exists()


def _imported_modules(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.append((node.lineno, node.module))
        elif isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
    return found


def test_una_carpeta_de_agente_no_importa_de_otra() -> None:
    # Cada agente usa solo lo común (agents/common.py, state, knowledge, game, …):
    # así se puede leer, cambiar o reemplazar uno sin tocar los demás
    folder = Path(graph_module.__file__).parent
    names = {node.name for node in NODES}
    problems = []
    for name in names:
        others = tuple(f"onboarding.agents.{other}" for other in names - {name})
        for path in sorted((folder / name).rglob("*.py")):
            for line, module in _imported_modules(path):
                if module.startswith(others):
                    problems.append(f"{path.relative_to(folder)}:{line} importa {module}")
    assert not problems, "Una carpeta de agente importa de otra:\n" + "\n".join(problems)
