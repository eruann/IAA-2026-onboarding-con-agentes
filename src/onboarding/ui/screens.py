# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Las pantallas de quien usa el asistente: Empleado (`/ui/empleado`) y Jefe
(`/ui/jefe`). Las dos tienen el chat con el coordinador, que hace lo que después
va a hacer Slack, y un tablero propio al lado.

Son una base para que cada rol construya encima: los tableros muestran lo que ya
existe (el Empleado, sus misiones, puntos y nivel; el Jefe, el panel) y dejan
marcado lo que falta.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from nicegui import run, ui

from onboarding.agents.validate_evidence import review_evidence
from onboarding.game import (
    CAN_SUBMIT,
    STATUS_LABELS,
    EmployeeBoard,
    MissionError,
    RewardError,
    RewardOption,
    apply_agent_review,
    employee_board,
    redeem,
    redemption_history,
    reward_options,
    submit_evidence,
)
from onboarding.llm import get_structured_model, model_catalog
from onboarding.ui.chat import chat
from onboarding.ui.layout import load_session, page_frame, setup_page, sidebar

logger = logging.getLogger(__name__)

# Lo que ve el jefe en el panel cuando el agente no pudo dar un veredicto
# (el panel lo muestra como "Revisión del agente: …")
AGENT_FAILED_NOTE = "No pudo dar un veredicto porque falló el modelo."
AgentResult = tuple[str, str]  # (veredicto, nota)

# El color de cada estado (el nombre sale de game.STATUS_LABELS, el mismo del panel)
STATUS_COLORS = {
    "pending": "grey-7",
    "submitted": "orange-8",
    "approved": "positive",
    "rejected": "negative",
}


# Entregar una misión: recibe la key de la misión y el texto de la evidencia
OnSubmit = Callable[[str, str], Awaitable[None]]

# La base guarda las fechas en UTC; a la persona se le muestran en su hora
LOCAL_TIMEZONE = ZoneInfo("America/Argentina/Buenos_Aires")


def _local_date(iso: str) -> str:
    """Una fecha ISO de la base (en UTC) como día local: `dd/mm/aaaa`."""
    return datetime.fromisoformat(iso).astimezone(LOCAL_TIMEZONE).strftime("%d/%m/%Y")


def _agent_review(person_key: str, quest_key: str, text: str) -> AgentResult:
    """El agente revisa la evidencia y su veredicto queda guardado en la misión: una
    recomendación, porque la misión la confirma el jefe. Devuelve (veredicto, nota).

    Revisa con el modelo de la configuración (perfil estructurado, ADR 0014), no con
    el de la barra lateral: quien entrega no elige quién le revisa.

    Si el modelo falla (sin key, sin red, una respuesta rara), la misión queda para el
    jefe con una nota que lo dice. Si la misión ya no espera aprobación (el jefe la
    decidió mientras el modelo contestaba), `apply_agent_review` tira `MissionError`.
    """
    try:
        review = review_evidence(text, quest_key, get_structured_model())
        verdict = review.verdict
        note = review.missing if verdict == "incomplete" else review.reason
    except Exception:
        logger.exception("El agente no pudo revisar la evidencia de «%s»", quest_key)
        verdict, note = "needs_review", AGENT_FAILED_NOTE
    apply_agent_review(person_key, quest_key, verdict, note)
    return verdict, note


def _employee_board(
    board: EmployeeBoard,
    on_submit: OnSubmit | None = None,
    on_shop: Callable[[], Awaitable[None]] | None = None,
    history: list[dict] | None = None,
) -> None:
    """Nivel, puntos y una tarjeta por misión. Con `on_submit`, las pendientes y las
    rechazadas se pueden entregar desde la tarjeta; con `on_shop`, un botón abre el
    catálogo de canje; `history` es lo ya canjeado."""
    with ui.row().classes("items-center gap-3"):
        ui.badge(board.level, color="primary").classes("text-subtitle2 q-pa-sm")
        ui.label(f"{board.earned} puntos ganados · {board.available} para canjear").classes(
            "texto-suave"
        )
        if on_shop is not None:
            ui.button("Canjear puntos", on_click=on_shop).props("outline dense")
    if not board.missions:
        ui.label("Todavía no tenés misiones asignadas.").classes("texto-suave")
    for mission in board.missions:
        label = STATUS_LABELS.get(mission.status, mission.status)
        if mission.status == "rejected":
            label += ": revisala y volvé a entregar"
        color = STATUS_COLORS.get(mission.status, "grey-7")
        with ui.card().classes("w-full seccion shadow-none"):
            with ui.row().classes("w-full items-center no-wrap"):
                ui.label(mission.title).classes("text-subtitle1 text-weight-medium")
                ui.space()
                ui.badge(f"{mission.points} pts", color="grey-5")
            ui.badge(label, color=color)
            if mission.status == "rejected" and mission.review_note:
                ui.label(f"Te falta: {mission.review_note}").classes("text-negative")
            ui.label(mission.description).classes("texto-suave")
            ui.label(f"Evidencia: {mission.evidence_required}").classes("text-caption")
            if on_submit is not None and mission.status in CAN_SUBMIT:
                evidence = (
                    ui.textarea(placeholder="Contá qué hiciste y qué lo prueba")
                    .props("outlined autogrow dense")
                    .classes("w-full")
                )
                ui.button(
                    "Entregar",
                    # Los valores por defecto fijan esta misión y este campo
                    on_click=lambda key=mission.key, field=evidence: on_submit(
                        key, field.value or ""
                    ),
                ).props("unelevated dense")
    if history:
        ui.label("Lo que canjeaste").classes("text-subtitle1 text-weight-medium q-mt-md")
        for item in history:
            date = _local_date(item["created_at"])
            ui.label(f"{item['title']} · {item['points_spent']} pts · {date}").classes(
                "texto-suave"
            )
    # TODO(experiencia): el dial de tono.


async def _confirm_redeem(option: RewardOption) -> bool:
    """Un canje no se puede deshacer: se pregunta antes."""
    with ui.dialog() as ask, ui.card():
        ui.label(f"¿Canjear «{option.title}» por {option.cost} puntos?").classes("text-subtitle1")
        ui.label("Un canje no se puede deshacer.").classes("text-caption texto-suave")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancelar", on_click=lambda: ask.submit(False)).props("flat")
            ui.button("Sí, canjear", on_click=lambda: ask.submit(True)).props("unelevated")
    answer = await ask
    if not ask.is_deleted:  # cerrado no se borra solo: así no se acumulan
        ask.delete()
    return bool(answer)


def _catalog_dialog(
    available: int,
    options: list[RewardOption],
    on_redeem: Callable[[RewardOption], Awaitable[None]],
) -> ui.dialog:
    """La ventana del catálogo: cada premio con su costo; los que no alcanzan, con el
    botón desactivado y cuánto falta."""
    with ui.dialog() as dialog, ui.card().classes("w-96"):
        ui.label("Canjear puntos").classes("text-h6")
        ui.label(f"Tenés {available} puntos para canjear.").classes("texto-suave")
        if not options:
            ui.label("Todavía no hay premios en el catálogo.").classes("texto-suave")
        for option in options:
            with ui.row().classes("w-full items-center no-wrap"):
                with ui.column().classes("gap-0"):
                    ui.label(option.title)
                    detail = f"{option.cost} pts"
                    if not option.affordable:
                        detail += f" · te faltan {option.missing}"
                    ui.label(detail).classes("text-caption texto-suave")
                ui.space()
                button = ui.button(
                    "Canjear", on_click=lambda option=option: on_redeem(option)
                ).props("unelevated dense")
                if not option.affordable:
                    button.disable()
        with ui.row().classes("w-full justify-end"):
            ui.button("Cerrar", on_click=dialog.close).props("flat")
    return dialog


async def _screen(title: str, manager: bool):
    """Lo común: estilo, sesión, barra lateral. Devuelve (prefs, modelos, selector) o
    None si no entró nadie (y lo manda a la entrada)."""
    dark = setup_page()
    prefs = await load_session(dark)
    if not prefs.get("person") or (manager and not prefs.get("as_manager")):
        ui.navigate.to("./")
        return None
    catalog = await run.io_bound(model_catalog)
    model_select = sidebar(prefs, catalog, dark, title=f"{title} · {prefs['name']}").main
    return prefs, catalog.options, model_select


# recorrido: pantalla-jefe
@ui.page("/jefe", response_timeout=20)
async def manager_screen() -> None:
    screen = await _screen("Jefe", manager=True)
    if screen is None:
        return
    prefs, models, model_select = screen
    with ui.row().classes("w-full no-wrap items-start q-pa-md gap-6"):
        with ui.column().classes("w-1/2 gap-4"):
            ui.label("Chat").classes("text-h6")
            chat(
                models,
                model_select,
                prefs["name"],
                greeting=f"Hola {prefs['name']}, preguntame por tu equipo o por la empresa.",
            )
        with ui.column().classes("w-1/2 gap-2"):
            ui.label("Misiones de tus ingresantes").classes("text-h6")
            page_frame(f"/panel?manager_key={prefs['person']}", height="80vh")


# recorrido: pantalla-empleado
@ui.page("/empleado", response_timeout=20)
async def employee_screen() -> None:
    screen = await _screen("Empleado", manager=False)
    if screen is None:
        return
    prefs, models, model_select = screen
    with ui.row().classes("w-full no-wrap items-start q-pa-md gap-6"):
        with ui.column().classes("w-1/2 gap-4"):
            ui.label("Chat").classes("text-h6")
            chat(models, model_select, prefs["name"])
        with ui.column().classes("w-1/2 gap-2"):
            ui.label("Mis misiones").classes("text-h6")
            board_column = ui.column().classes("w-full gap-2")
            # Las ventanas del canje cuelgan de acá y no del tablero: así recargar el
            # tablero no las cierra
            dialog_host = ui.element()

    person_key = prefs["person"]
    catalog: ui.dialog | None = None  # la ventana del catálogo abierta por última vez
    approvers: dict[str, str] = {}  # misión → quién la aprueba

    async def show_board() -> None:
        board = await run.io_bound(employee_board, person_key)
        history = await run.io_bound(redemption_history, person_key)
        approvers.update({mission.key: mission.approver for mission in board.missions})
        board_column.clear()
        with board_column:
            _employee_board(board, submit, open_catalog, history)

    async def open_catalog() -> None:
        nonlocal catalog
        # El saldo se vuelve a leer: el tablero en pantalla puede ser de antes de que
        # el jefe aprobara algo. El canje igual lo vuelve a controlar en la base.
        board = await run.io_bound(employee_board, person_key)
        options = await run.io_bound(reward_options, board.available)
        if catalog is not None and not catalog.is_deleted:
            catalog.delete()  # la ventana anterior, ya cerrada
        with dialog_host:
            dialog = _catalog_dialog(board.available, options, lambda option: buy(option, dialog))
        catalog = dialog
        dialog.open()
        await show_board()  # que los puntos de arriba digan lo mismo que el catálogo

    async def buy(option: RewardOption, dialog: ui.dialog) -> None:
        if not await _confirm_redeem(option):
            return
        try:
            remaining = await run.io_bound(redeem, person_key, option.key)
        except RewardError as error:
            # El catálogo quedó viejo (otro canje, otra pestaña): se cierra y se
            # recarga el tablero con el saldo real
            ui.notify(str(error), type="warning")
        else:
            ui.notify(f"Canjeaste «{option.title}». Te quedan {remaining} puntos.", type="positive")
        dialog.close()
        await show_board()

    async def submit(quest_key: str, text: str) -> None:
        try:
            await run.io_bound(submit_evidence, person_key, quest_key, text)
        except MissionError as error:
            ui.notify(str(error), type="warning")
            return
        if approvers.get(quest_key) != "agent":
            ui.notify(
                "Listo: tu evidencia quedó entregada. Ahora la revisa tu jefe.", type="positive"
            )
        else:
            try:
                verdict, note = await run.io_bound(_agent_review, person_key, quest_key, text)
            except MissionError as error:
                # El jefe la decidió mientras el modelo contestaba: el tablero lo muestra
                ui.notify(str(error), type="warning")
                await show_board()
                return
            except Exception:
                # No se pudo guardar el veredicto: la misión sigue esperando al jefe
                logger.exception("No se pudo guardar el veredicto del agente")
                verdict, note = "needs_review", ""
            if verdict == "approved":
                ui.notify(
                    "El agente revisó tu evidencia y recomienda aprobarla. "
                    "Ahora la confirma tu jefe.",
                    type="positive",
                )
            elif verdict == "incomplete":
                ui.notify(f"Te falta algo: {note}", type="warning", multi_line=True)
            else:
                ui.notify("Listo: tu evidencia quedó entregada. La va a revisar tu jefe.")
        await show_board()

    await show_board()
