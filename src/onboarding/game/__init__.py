# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Misiones, puntos, canje y tono. Titular: rol Experiencia.

El taller de este rol está con su agente, en agents/validate_evidence/.
"""

from onboarding.game.board import (
    EmployeeBoard,
    ManagerBoard,
    MissionCard,
    PendingMission,
    employee_board,
    manager_board,
)
from onboarding.game.data import sync_game_data
from onboarding.game.missions import (
    CAN_SUBMIT,
    AgentVerdict,
    Decision,
    MissionError,
    apply_agent_review,
    decide_mission,
    submit_evidence,
)
from onboarding.game.people import PersonCard, list_people, org_chart_problems
from onboarding.game.points import level_for
from onboarding.game.quests import (
    MAX_QUESTS,
    MIN_QUESTS,
    REVIEW_COLUMNS,
    STATUS_LABELS,
    Quest,
    QuestStatus,
    approver_label,
    check_quests,
    field_problems,
    is_positive_int,
    quests_in_data,
    review_rows,
)
from onboarding.game.rewards import (
    RewardError,
    RewardOption,
    list_rewards,
    redeem,
    redemption_history,
    reward_options,
)
from onboarding.game.tone import Tone, current_tone, tone_text
from onboarding.game.transparency import LEARNED, NOT_STORED, StoredData, stored_data

# recorrido: juego-interfaz
__all__ = [
    "CAN_SUBMIT",
    "LEARNED",
    "MAX_QUESTS",
    "MIN_QUESTS",
    "NOT_STORED",
    "REVIEW_COLUMNS",
    "STATUS_LABELS",
    "AgentVerdict",
    "Decision",
    "EmployeeBoard",
    "ManagerBoard",
    "MissionCard",
    "MissionError",
    "PendingMission",
    "PersonCard",
    "Quest",
    "QuestStatus",
    "RewardError",
    "RewardOption",
    "StoredData",
    "Tone",
    "apply_agent_review",
    "approver_label",
    "check_quests",
    "current_tone",
    "decide_mission",
    "employee_board",
    "field_problems",
    "is_positive_int",
    "level_for",
    "list_people",
    "list_rewards",
    "manager_board",
    "org_chart_problems",
    "quests_in_data",
    "redeem",
    "redemption_history",
    "review_rows",
    "reward_options",
    "stored_data",
    "submit_evidence",
    "sync_game_data",
    "tone_text",
]
