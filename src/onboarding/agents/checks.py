# andamiaje
# Este archivo es andamiaje: una ayuda para que el equipo de estudiantes
# construya, pruebe o entienda el producto (talleres, diagramas, guías).
# No es parte del producto.

"""Pruebas del taller de Agentes: revisan los agentes de los demás roles y cómo
encajan con el coordinador. No son parte del producto."""

import time

import yaml
from langchain_core.language_models import BaseChatModel, FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage

from onboarding.agents.common import Models
from onboarding.agents.graph import NODES
from onboarding.agents.routing import classify
from onboarding.agents.run import TurnError, TurnResult, path_text, run_turn
from onboarding.agents.state import Intent, OnboardingState, Screen
from onboarding.llm import get_structured_model, load_prompt
from onboarding.paths import EVAL_DIR, repo_relative
from onboarding.workshop import ChatHistory, markdown_table

# De quién es cada nodo: lo declara cada agente (ver agents/graph.py)
NODE_ROLES = {node.name: node.role for node in NODES}
# Lo que el coordinador espera que devuelva un nodo: claves del estado y su tipo
STATE_KEYS = set(OnboardingState.__annotations__)
SAMPLE_INPUT = "¿Quién es el jefe de Compras? Para Excel avanzado, preguntale a Diego."
# Los mensajes con el nodo al que tendrían que ir, para medir el coordinador
ROUTING_SET = EVAL_DIR / "routing_messages.yaml"
SCREEN_NAMES = {"employee": "Empleado", "manager": "Jefe"}


def _fake_model() -> BaseChatModel:
    return FakeListChatModel(responses=["respuesta de prueba"])


def _contract_problems(update: object) -> list[str]:
    """Lo que no cumple lo que devolvió un nodo, según el estado del grafo."""
    if not isinstance(update, dict):
        return [f"devuelve {type(update).__name__}, no un dict"]
    problems = [f"{key} no es parte del estado" for key in update if key not in STATE_KEYS]
    output = update.get("output")
    if not isinstance(output, str) or not output.strip():
        problems.append("falta output (texto para la persona)")
    citations = update.get("citations", [])
    if not isinstance(citations, list) or not all(isinstance(c, str) for c in citations):
        problems.append("citations tiene que ser una lista de textos")
    referred = update.get("referred_to")
    if referred is not None and not isinstance(referred, str):
        problems.append("referred_to tiene que ser un nombre o None")
    return problems


def check_nodes(use_real_model: bool = False, model: BaseChatModel | None = None) -> str:
    """Corre cada nodo con un mensaje de ejemplo y revisa que devuelva lo que espera el
    coordinador. Salvo que se pida un modelo real, usa el fake: sin costo y sin red."""
    model = model if use_real_model and model else _fake_model()
    # Con el modelo real, cada nodo recibe también el del perfil estructurado
    models = Models(model, get_structured_model(model)) if use_real_model else Models.same(model)
    state: OnboardingState = {"input": SAMPLE_INPUT, "messages": [], "actor_name": "Ana"}
    rows = []
    for node in NODES:
        start = time.perf_counter()
        try:
            problems = _contract_problems(node.make(models)(dict(state)))
            result = "; ".join(problems) or "✅"
        except NotImplementedError as error:
            if "structured_output" in str(error):
                result = "ℹ️ el modelo fake no sabe salida estructurada: probalo con uno real"
            else:
                result = f"⏳ pendiente: {error}"
        except Exception as error:  # se muestra en la tabla, no corta la revisión
            result = f"❌ {type(error).__name__}: {str(error)[:160]}"
        rows.append((node.name, node.role, result, f"{time.perf_counter() - start:.1f} s"))
    which = "modelo fake" if isinstance(model, FakeListChatModel) else "modelo real"
    table = markdown_table(("nodo", "rol", "revisión", "tiempo"), rows)
    return f"Mensaje de ejemplo: «{SAMPLE_INPUT}» · {which}\n\n{table}"


def route_message(
    message: str, screen: Screen = "employee", model: BaseChatModel | None = None
) -> str:
    """A qué nodo manda el coordinador un mensaje escrito desde `screen`, y por qué,
    sin correr el nodo. Sin modelo, clasifica el del perfil estructurado."""
    decision = classify(message, screen, model=model)
    understood = decision.kind or "no pudo clasificar"
    return (
        f"El coordinador lo manda a **{decision.node}** ({NODE_ROLES.get(decision.node, '—')})."
        f"\n\nQué entendió: `{understood}` · {decision.reason}"
    )


def load_routing_set() -> list[dict]:
    """El set fijo de mensajes del coordinador (eval/routing_messages.yaml)."""
    if not ROUTING_SET.exists():
        raise FileNotFoundError(
            f"No está {ROUTING_SET}: el set de mensajes solo viene en la imagen de desarrollo."
        )
    return yaml.safe_load(ROUTING_SET.read_text(encoding="utf-8"))


def _history(case: dict) -> list:
    return [
        HumanMessage(text) if who == "user" else AIMessage(text)
        for who, text in case.get("history", [])
    ]


def check_routing(model: BaseChatModel | None = None) -> str:
    """Corre el coordinador sobre el set fijo de mensajes y dice cuántos manda al nodo
    esperado. Sin modelo, clasifica el del perfil estructurado (una llamada por
    mensaje)."""
    cases = load_routing_set()
    start = time.perf_counter()
    rows, hits = [], 0
    for case in cases:
        decision = classify(case["message"], case["screen"], _history(case), model)
        hit = decision.node == case["expected"]
        hits += hit
        rows.append(
            (
                case["id"],
                SCREEN_NAMES[case["screen"]],
                case["message"],
                case["expected"],
                decision.node,
                "✅" if hit else "❌",
                decision.reason,
            )
        )
    seconds = time.perf_counter() - start
    header = ("id", "pantalla", "mensaje", "esperado", "eligió", "", "por qué")
    return (
        f"**Aciertos: {hits} de {len(cases)} ({hits / len(cases):.0%})** · "
        f"{seconds:.1f} s en total\n\n{markdown_table(header, rows)}"
    )


def _run(
    question: str, history: tuple, intent: str | None, model, screen: Screen | None = None
) -> tuple[TurnResult, float]:
    start = time.perf_counter()
    try:
        result = run_turn(question, intent=intent, screen=screen, history=history, model=model)
    except TurnError as failure:
        # El error del modelo, no el del turno: así la interfaz lo explica
        raise failure.__cause__ from None
    return result, time.perf_counter() - start


def _side(title: str, result: TurnResult, seconds: float) -> str:
    return f"**{title}**\n\n{result.output}\n\n{path_text(result.path)} · **{seconds:.1f} s**"


def ab_test(
    node: Intent,
    question: str = "",
    screen: Screen = "employee",
    history: ChatHistory = (),
    model: BaseChatModel | None = None,
) -> str:
    """Prueba A/B: la misma pregunta por el coordinador (A), escrita desde `screen`, y
    directo a un nodo (B).

    Sin pregunta, repite el último mensaje del chat del taller con la conversación
    que había antes.
    """
    if not question.strip():
        last = max((i for i, (who, _) in enumerate(history) if who == "user"), default=None)
        if last is None:
            raise ValueError("Escribí una pregunta o mandá un mensaje en el chat del taller.")
        question, history = history[last][1], history[:last]
    a, a_seconds = _run(question, history, None, model, screen)
    b, b_seconds = _run(question, history, node, model)

    chosen = a.path[0] if a.path else "ninguno"
    same_node = (
        "✅ El coordinador eligió el mismo nodo."
        if chosen == node
        else f"⚠️ El coordinador eligió **{chosen}**; vos elegiste **{node}**."
    )
    same_answer = (
        "✅ Las respuestas son iguales."
        if a.output == b.output
        else "Las respuestas son distintas (con un modelo real puede pasar aunque vayan al "
        "mismo nodo)."
    )
    context = f"{len(history)} mensajes previos del chat" if history else "sin conversación previa"
    return "\n\n".join(
        [
            f"Pregunta: «{question}» · {context} · pantalla del {SCREEN_NAMES[screen]}",
            f"{same_node} {same_answer}",
            "---",
            _side("A · por el coordinador", a, a_seconds),
            "---",
            _side(f"B · directo a {node}", b, b_seconds),
        ]
    )


def show_prompt(node: Intent) -> str:
    """El prompt del nodo tal como lo recibe el modelo, antes del contexto y la
    conversación."""
    spec = next(spec for spec in NODES if spec.name == node)
    return f"`{repo_relative(spec.prompt)}`\n\n```markdown\n{load_prompt(spec.prompt)}\n```"


def ask_node(node: Intent, question: str, model: BaseChatModel | None = None) -> str:
    """Una pregunta suelta a un nodo: la respuesta, por dónde pasó y cuánto tardó."""
    result, seconds = _run(question, (), node, model)
    return f"{result.output}\n\n---\n\n{path_text(result.path)} · **{seconds:.1f} s**"
