# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""El agente que responde las preguntas del ingresante. Titular: rol RAG y evaluación.

Primero lo barato, sin LLM; el modelo, de respaldo:

1. `retrieve` trae los fragmentos más parecidos a la pregunta.
2. Una sola llamada al modelo estructurado: la respuesta, la frase del fragmento
   que la respalda (copiada tal cual), el documento y la sección. O que no hay
   respaldo.
3. El código verifica la cita, sin LLM: que el documento y la sección sean de un
   fragmento traído y que la frase esté en ese fragmento (`quote_is_supported`).
4. Sin respaldo, deriva con `who_knows_about`, y el texto lo arma el código: dice
   a quién preguntarle y si salió por un tema cercano.
"""

from pathlib import Path

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from onboarding.agents.common import Models, Node, NodeSpec
from onboarding.agents.state import OnboardingState
from onboarding.knowledge import (
    Expert,
    RetrievedChunk,
    quote_is_supported,
    retrieve,
    who_knows_about,
)
from onboarding.llm import invoke_structured, load_prompt

PROMPT = Path(__file__).with_name("prompt.md")

# Lo que tiene que devolver el modelo, como JSON Schema
_SCHEMA = {
    "title": "respuesta_con_cita",
    "description": "Respuesta a la pregunta con la frase del fragmento que la respalda.",
    "type": "object",
    "properties": {
        "respuesta": {
            "type": "string",
            "description": "Dos o tres oraciones, sin la fuente. Vacío si no hay respaldo.",
        },
        "cita": {
            "type": "string",
            "description": "La frase del fragmento que respalda la respuesta, copiada "
            "tal cual. Vacío si no hay respaldo.",
        },
        "documento": {"type": "string", "description": "El documento del fragmento citado."},
        "seccion": {"type": "string", "description": "La sección del fragmento citado."},
        "sin_respaldo": {
            "type": "boolean",
            "description": "true si ningún fragmento responde la pregunta.",
        },
    },
    "required": ["respuesta", "cita", "documento", "seccion", "sin_respaldo"],
}


def _context(chunks: list[RetrievedChunk]) -> str:
    fragments = "\n\n".join(
        f'<fragmento documento="{chunk.document}" seccion="{chunk.section}">\n'
        f"{chunk.text}\n</fragmento>"
        for chunk in chunks
    )
    return f"<fragmentos>\n{fragments}\n</fragmentos>"


def _messages(state: OnboardingState, context: str) -> list[BaseMessage]:
    """Lo mismo que arma `ask_model` (agents/common.py): prompt, contexto, nombre,
    conversación previa y el texto del turno."""
    system = f"{load_prompt(PROMPT)}\n\n{context}"
    if state.get("actor_name"):
        system += f"\n\nLa persona se llama {state['actor_name']}. Llamala por su nombre."
    return [SystemMessage(system), *state.get("messages", []), HumanMessage(state.get("input", ""))]


def _ask(model: BaseChatModel, state: OnboardingState, chunks: list[RetrievedChunk]) -> dict:
    try:
        # Con lugar para razonar: si la respuesta no entra en el tope, reintenta
        output = invoke_structured(model, _SCHEMA, _messages(state, _context(chunks)))
    except NotImplementedError:
        # El modelo no sabe devolver datos con forma fija (el fake): sin respaldo
        return {}
    return output if isinstance(output, dict) else {}


def _text(output: dict, key: str) -> str:
    value = output.get(key)
    return value.strip() if isinstance(value, str) else ""


def _source(chunk: RetrievedChunk) -> str:
    return f"{chunk.document} § {chunk.section}" if chunk.section else chunk.document


def _verified_source(output: dict, chunks: list[RetrievedChunk]) -> str | None:
    """La fuente de la cita si se pudo verificar, sin LLM: el documento y la sección
    son de un fragmento traído y la frase está, tal cual, en ese fragmento."""
    cited = (_text(output, "documento"), _text(output, "seccion"))
    quote = _text(output, "cita")
    for chunk in chunks:
        if (chunk.document, chunk.section) == cited and quote_is_supported(quote, chunk.text):
            return _source(chunk)
    return None


def _with_position(expert: Expert) -> str:
    # Copiado de agents/extract_knowledge/node.py: una carpeta de agente no importa
    # de otra. "**Ignacio Pereyra** (Gerente de Aseguramiento de Calidad (QA), Farmalog Sur)"
    details = ", ".join(part for part in (expert.position, expert.organization) if part)
    return f"**{expert.name}**" + (f" ({details})" if details else "")


def _refer(question: str, model: BaseChatModel) -> dict:
    """Sin respaldo en la documentación: a quién preguntarle, según el grafo. El
    texto lo arma el código, no el modelo, para que no invente a nadie."""
    try:
        experts = who_knows_about(question, model=model, detailed=True)
    except NotImplementedError:
        # El modelo no sabe devolver datos con forma fija (el fake): solo por palabras
        experts = who_knows_about(question, detailed=True)
    intro = f"No encontré «{question.strip(' ¿?.!')}» en la documentación."
    if not experts:
        return {
            "output": f"{intro} Tampoco sé quién sabe del tema: probá con tu jefe o con RRHH.",
            "citations": [],
            "referred_to": None,
        }
    expert = experts[0]
    nearby = f" Lo más cercano que sabe la gente: **{expert.about}**." if expert.nearby else ""
    return {
        "output": f"{intro}{nearby} Preguntale a {_with_position(expert)}.",
        "citations": [],
        "referred_to": expert.name,
    }


# recorrido: nodo-respuesta
def make_answer_question(models: Models) -> Node:
    def answer_question(state: OnboardingState) -> dict:
        question = state.get("input", "")
        chunks = retrieve(question)
        if chunks:
            output = _ask(models.structured, state, chunks)
            answer = _text(output, "respuesta")
            source = _verified_source(output, chunks)
            if not output.get("sin_respaldo") and answer and source:
                return {
                    "output": f"{answer}\n\n(Fuente: {source})",
                    "citations": [source],
                    "referred_to": None,
                }
        # Sin fragmentos, el modelo dijo que no alcanzan o la cita no se verificó
        return _refer(question, models.structured)

    return answer_question


NODE = NodeSpec(
    "answer_question", "Responder pregunta", "RAG y evaluación", make_answer_question, PROMPT
)
