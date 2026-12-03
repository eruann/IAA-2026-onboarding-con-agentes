# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""El coordinador: a qué agente va cada mensaje. Titular: rol Agentes.

Decide el modelo, el código pone los límites:

1. El modelo estructurado (ADR 0014) dice qué quiere la persona (`Kind`), con sus
   instrucciones en `routing_prompt.md`. Solo puede elegir lo que permite la
   pantalla desde la que escribe: el Empleado no arma misiones y el Jefe no entrega
   evidencia.
2. El código pasa de eso al nodo con una tabla fija (`KIND_NODES`).
3. "¿Quién sabe de X?" va al grafo solo si es una pregunta: sin "?",
   `extract_knowledge` extrae del texto y escribe en el grafo.
4. Si el modelo falla, o no sabe dar salida estructurada (el fake), el mensaje va a
   `answer_question`, que no escribe nada: el chat nunca se cae por el coordinador.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from onboarding.agents.state import Intent, Screen
from onboarding.llm import get_structured_model, invoke_structured, load_prompt

logger = logging.getLogger(__name__)

PROMPT = Path(__file__).with_name("routing_prompt.md")

# Qué quiere la persona: lo que elige el modelo (ver routing_prompt.md)
Kind = Literal["company_question", "who_knows", "evidence", "new_quest", "sensitive"]

# A qué nodo va cada cosa. Lo sensible va a answer_question, que lo deriva a RRHH.
KIND_NODES: dict[str, Intent] = {
    "company_question": "answer_question",
    "who_knows": "extract_knowledge",
    "evidence": "validate_evidence",
    "new_quest": "generate_quest",
    "sensitive": "answer_question",
}

# Lo que se puede pedir desde cada pantalla. Sin pantalla (Slack más adelante, o el
# chat del taller de Agentes), cualquiera.
SCREEN_KINDS: dict[str, tuple[Kind, ...]] = {
    "employee": ("company_question", "who_knows", "evidence", "sensitive"),
    "manager": ("company_question", "who_knows", "new_quest", "sensitive"),
}
SCREEN_LABELS: dict[str, str] = {
    "employee": "la pantalla del Empleado: alguien que está entrando a la empresa",
    "manager": "la pantalla del Jefe: alguien con ingresantes a cargo",
}

DEFAULT_NODE: Intent = "answer_question"
# Cuántos mensajes previos de la conversación ve el modelo para entender el último
HISTORY_MESSAGES = 4


@dataclass(frozen=True)
class Route:
    """Lo que decidió el coordinador. `kind` es None si no se pudo clasificar."""

    node: Intent
    kind: Kind | None
    reason: str


def _schema(kinds: Sequence[str]) -> dict:
    """Lo que tiene que devolver el modelo, como JSON Schema."""
    return {
        "title": "ruteo",
        "description": "Qué quiere la persona con su último mensaje.",
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(kinds)},
            "reason": {"type": "string", "description": "Una línea: por qué."},
        },
        "required": ["kind", "reason"],
    }


def _messages(text: str, screen: Screen | None, history: Sequence[BaseMessage]) -> list:
    system = load_prompt(PROMPT)
    if screen in SCREEN_LABELS:
        system += f"\n\nLa persona escribe desde {SCREEN_LABELS[screen]}."
    previous = "\n".join(
        f"{'Persona' if message.type == 'human' else 'Asistente'}: {message.content}"
        for message in history[-HISTORY_MESSAGES:]
    )
    conversation = f"<conversacion>\n{previous}\n</conversacion>\n\n" if previous else ""
    return [SystemMessage(system), HumanMessage(f"{conversation}<mensaje>\n{text}\n</mensaje>")]


def classify(
    text: str,
    screen: Screen | None = None,
    history: Sequence[BaseMessage] = (),
    model: BaseChatModel | None = None,
) -> Route:
    """A qué nodo va `text`, escrito desde `screen`, y por qué. Sin modelo, el del
    perfil estructurado."""
    if not text.strip():
        return Route(DEFAULT_NODE, None, "El mensaje está vacío.")
    kinds = SCREEN_KINDS.get(screen or "", get_args(Kind))
    model = model or get_structured_model()
    try:
        output = invoke_structured(model, _schema(kinds), _messages(text, screen, history))
    except NotImplementedError:
        return Route(
            DEFAULT_NODE, None, "El modelo no sabe dar salida estructurada: va a responder."
        )
    except Exception:
        # Sin clasificar, el mensaje igual se responde: el error queda en el log
        logger.warning("El coordinador no pudo clasificar el mensaje", exc_info=True)
        return Route(DEFAULT_NODE, None, "Falló el modelo al clasificar: va a responder.")

    kind = output.get("kind") if isinstance(output, dict) else None
    reason = str(output.get("reason") or "").strip() if isinstance(output, dict) else ""
    if kind not in kinds:
        return Route(DEFAULT_NODE, None, f"El modelo eligió «{kind}», que no vale acá.")
    if kind == "who_knows" and not text.rstrip().endswith("?"):
        # extract_knowledge consulta el grafo solo con "?"; sin eso extrae y escribe.
        # answer_question también deriva con el grafo si la documentación no alcanza.
        return Route(DEFAULT_NODE, kind, f"{reason} Sin «?», va a responder preguntas.")
    return Route(KIND_NODES[kind], kind, reason)
