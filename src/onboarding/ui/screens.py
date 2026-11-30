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

from collections.abc import Awaitable, Callable

from nicegui import run, ui

from onboarding.game import (
    CAN_SUBMIT,
    STATUS_LABELS,
    EmployeeBoard,
    MissionError,
    employee_board,
    submit_evidence,
)
from onboarding.llm import model_catalog
from onboarding.ui.chat import chat
from onboarding.ui.layout import load_session, page_frame, setup_page, sidebar

# El color de cada estado (el nombre sale de game.STATUS_LABELS, el mismo del panel)
STATUS_COLORS = {
    "pending": "grey-7",
    "submitted": "orange-8",
    "approved": "positive",
    "rejected": "negative",
}


# Entregar una misión: recibe la key de la misión y el texto de la evidencia
OnSubmit = Callable[[str, str], Awaitable[None]]


def _employee_board(board: EmployeeBoard, on_submit: OnSubmit | None = None) -> None:
    """Nivel, puntos y una tarjeta por misión; con `on_submit`, las pendientes y las
    rechazadas se pueden entregar desde la tarjeta."""
    with ui.row().classes("items-center gap-3"):
        ui.badge(board.level, color="primary").classes("text-subtitle2 q-pa-sm")
        ui.label(f"{board.earned} puntos ganados · {board.available} para canjear").classes(
            "texto-suave"
        )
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
    # TODO(experiencia): el canje con los puntos disponibles y el dial de tono.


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

    person_key = prefs["person"]

    async def show_board() -> None:
        board = await run.io_bound(employee_board, person_key)
        board_column.clear()
        with board_column:
            _employee_board(board, submit)

    async def submit(quest_key: str, text: str) -> None:
        try:
            await run.io_bound(submit_evidence, person_key, quest_key, text)
        except MissionError as error:
            ui.notify(str(error), type="warning")
            return
        ui.notify("Listo: tu evidencia quedó entregada. Ahora la revisa tu jefe.", type="positive")
        await show_board()

    await show_board()
