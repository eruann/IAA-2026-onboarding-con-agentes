# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""El agente que revisa la evidencia de una misión. Titular: rol Experiencia.

Primero decide (`review_evidence`, con el modelo estructurado y sus instrucciones
en `review_prompt.md`): de qué misión es la evidencia y si queda aprobada, pasa a
revisión humana o está incompleta. Después le cuenta el veredicto a la persona
(`ask_model` + `prompt.md`). No escribe en la base: solo recomienda.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from onboarding.agents.common import Models, Node, NodeSpec, ask_model
from onboarding.agents.state import OnboardingState
from onboarding.game import quests_in_data
from onboarding.llm import get_structured_model, load_prompt

PROMPT = Path(__file__).with_name("prompt.md")  # el del agente
REVIEW_PROMPT = Path(__file__).with_name("review_prompt.md")  # el de review_evidence

Verdict = Literal["approved", "needs_review", "incomplete"]
VERDICT_LABELS: dict[str, str] = {
    "approved": "aprobada",
    "needs_review": "revisión humana",
    "incomplete": "incompleta",
}
# Solo en las misiones con `approver: agent` el veredicto puede salir aprobado, y
# aun así es una recomendación: la confirma el jefe (game.apply_agent_review)
AGENT_APPROVER = "agent"
APPROVER_LABELS: dict[str, str] = {"manager": "tu jefe", "helpdesk": "Mesa de Ayuda"}
UNKNOWN_QUEST = "ninguna"
# La evidencia viaja entre estas etiquetas: es lo que se revisa, no instrucciones
EVIDENCE_TAG = re.compile(r"<\s*/?\s*evidencia\s*>", re.IGNORECASE)


@dataclass(frozen=True)
class EvidenceReview:
    """El veredicto sobre una evidencia. `quest_key` es None si no se reconoció la misión."""

    quest_key: str | None
    quest_title: str | None
    verdict: Verdict
    reason: str
    missing: str = ""


def _schema(quest_keys: list[str]) -> dict:
    """Lo que tiene que devolver el modelo, como JSON Schema."""
    return {
        "title": "revision_de_evidencia",
        "description": "Veredicto sobre la evidencia de una misión de onboarding.",
        "type": "object",
        "properties": {
            "quest_key": {"type": "string", "enum": [*quest_keys, UNKNOWN_QUEST]},
            "verdict": {"type": "string", "enum": list(get_args(Verdict))},
            "reason": {"type": "string", "description": "Una línea: por qué."},
            "missing": {
                "type": "string",
                "description": "Si está incompleta, qué falta exactamente. Si no, vacío.",
            },
        },
        "required": ["quest_key", "verdict", "reason", "missing"],
    }


def _quests_context(quests: list[dict]) -> str:
    lines = [
        f"- {quest['key']}: {quest['title']}. {quest['description']} "
        f"Evidencia que pide: {quest['evidence_required']}"
        for quest in quests
    ]
    return "<misiones>\n" + "\n".join(lines) + "\n</misiones>"


def _as_evidence(text: str) -> str:
    """La evidencia entre `<evidencia>` y `</evidencia>`. Si la persona escribió esas
    etiquetas, se sacan: así no puede cerrar el bloque y seguir con instrucciones."""
    return f"<evidencia>\n{EVIDENCE_TAG.sub('', text).strip()}\n</evidencia>"


def _needs_review(quest: dict | None, reason: str) -> EvidenceReview:
    return EvidenceReview(
        quest["key"] if quest else None, quest["title"] if quest else None, "needs_review", reason
    )


def review_evidence(
    evidence: str, quest_key: str = "", model: BaseChatModel | None = None
) -> EvidenceReview:
    """Decide si la evidencia alcanza. `quest_key` vacío: el modelo reconoce la misión.

    Ante la duda, nunca rechaza: pasa a revisión humana. Una misión que aprueba otra
    persona (el jefe, Mesa de Ayuda) nunca queda aprobada por el agente.
    """
    quests = {quest["key"]: quest for quest in quests_in_data()}
    if quest_key and quest_key not in quests:
        return _needs_review(None, f"No hay ninguna misión con la clave «{quest_key}».")
    if not evidence.strip():
        quest = quests.get(quest_key)
        return EvidenceReview(
            quest_key or None,
            quest["title"] if quest else None,
            "incomplete",
            "No hay evidencia para revisar.",
            "Contá qué hiciste y qué lo prueba.",
        )

    # Sin modelo explícito, el del perfil estructurado (regla 5)
    model = model or get_structured_model()
    system = f"{load_prompt(REVIEW_PROMPT)}\n{_quests_context(list(quests.values()))}"
    if quest_key:
        system += f"\n\nLa evidencia es de la misión «{quest_key}»."
    try:
        reviewer = model.with_structured_output(_schema(list(quests)), method="json_schema")
        output = (
            reviewer.invoke([SystemMessage(system), HumanMessage(_as_evidence(evidence))]) or {}
        )
    except NotImplementedError:
        # El modelo no sabe devolver datos con forma fija (el fake): decide una persona,
        # y el motivo lo dice, para que no parezca un problema de la evidencia
        return _needs_review(
            quests.get(quest_key),
            "El modelo elegido no sabe dar un veredicto: probalo con uno real.",
        )

    quest = quests.get(quest_key or output.get("quest_key", ""))
    verdict = output.get("verdict")
    if quest is None:
        return _needs_review(None, "No pude reconocer de qué misión es la evidencia.")
    if verdict not in VERDICT_LABELS:
        return _needs_review(quest, "No pude revisarla automáticamente.")
    reason = output.get("reason", "").strip()
    if verdict == "approved" and quest["approver"] != AGENT_APPROVER:
        who = APPROVER_LABELS.get(quest["approver"], quest["approver"])
        return _needs_review(quest, f"Recomiendo aprobarla: {reason} La decisión es de {who}.")
    missing = output.get("missing", "").strip() if verdict == "incomplete" else ""
    return EvidenceReview(quest["key"], quest["title"], verdict, reason, missing)


def _review_context(review: EvidenceReview) -> str:
    """El veredicto, como contexto para el prompt del agente."""
    lines = [
        f"misión: {review.quest_title or '(no reconocida)'}",
        f"veredicto: {VERDICT_LABELS[review.verdict]}",
        f"motivo: {review.reason}",
    ]
    if review.missing:
        lines.append(f"falta: {review.missing}")
    return "<veredicto>\n" + "\n".join(lines) + "\n</veredicto>"


# recorrido: nodo-evidencia
def make_validate_evidence(models: Models) -> Node:
    def validate_evidence(state: OnboardingState) -> dict:
        # La aprobación final del jefe siempre gana sobre el agente: acá solo se
        # recomienda, no se cambia el estado de ninguna misión.
        review = review_evidence(state.get("input", ""), model=models.structured)
        return {"output": ask_model(models.main, PROMPT, state, _review_context(review))}

    return validate_evidence


NODE = NodeSpec(
    "validate_evidence", "Validar evidencia", "Experiencia", make_validate_evidence, PROMPT
)
