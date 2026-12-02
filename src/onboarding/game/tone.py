# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Dial de tono: de checklist seria a mapa con avatares.

Cada empresa elige dónde pararse (`TONE` en el .env). El tono cambia los textos,
nunca las reglas del juego ni los permisos: los puntos, los niveles y quién
aprueba son los mismos en los tres.
"""

from enum import StrEnum

from onboarding.config import get_settings


class Tone(StrEnum):
    SERIOUS = "serious"  # checklist con reconocimiento
    BALANCED = "balanced"  # misiones con puntos, sin avatares
    PLAYFUL = "playful"  # mapa, niveles, avatares


DEFAULT_TONE = Tone.BALANCED

# Los textos de la pantalla del Empleado en cada tono. Todos los tonos tienen las
# mismas claves (un test lo controla); los {campos} se completan con `tone_text`.
TEXTS: dict[Tone, dict[str, str]] = {
    Tone.SERIOUS: {
        "board_title": "Tareas de incorporación",
        "points": "Reconocimiento: {earned} puntos · {available} disponibles",
        "level": "Etapa: {level}",
        "no_missions": "Todavía no tenés tareas asignadas.",
        "submit": "Entregar",
        "submitted": "Evidencia entregada. La revisa tu jefe.",
        "incomplete": "Falta completar la evidencia: {note}",
        "agent_recommends": "El agente revisó la evidencia y recomienda aprobarla. "
        "La confirma tu jefe.",
    },
    Tone.BALANCED: {
        "board_title": "Mis misiones",
        "points": "{earned} puntos ganados · {available} para canjear",
        "level": "{level}",
        "no_missions": "Todavía no tenés misiones asignadas.",
        "submit": "Entregar",
        "submitted": "Listo: tu evidencia quedó entregada. Ahora la revisa tu jefe.",
        "incomplete": "Te falta algo: {note}",
        "agent_recommends": "El agente revisó tu evidencia y recomienda aprobarla. "
        "Ahora la confirma tu jefe.",
    },
    Tone.PLAYFUL: {
        "board_title": "🗺️ Tu mapa de misiones",
        "points": "⭐ {earned} puntos · 🎁 {available} para canjear",
        "level": "🏅 {level}",
        "no_missions": "Tu mapa todavía está vacío: pronto llegan tus misiones.",
        "submit": "¡Entregar!",
        "submitted": "🚀 ¡Enviada! Tu jefe la va a revisar.",
        "incomplete": "🧩 ¡Casi! Te falta algo: {note}",
        "agent_recommends": "🤖 ¡El agente dice que está bien! Ahora tu jefe la confirma "
        "y sumás los puntos.",
    },
}


def current_tone() -> Tone:
    """El tono que eligió la empresa en la configuración."""
    return Tone(get_settings().tone)


def tone_text(key: str, tone: Tone | None = None, **values: object) -> str:
    """El texto `key` en el tono pedido (por defecto, el de la empresa)."""
    return TEXTS[tone or current_tone()][key].format(**values)
