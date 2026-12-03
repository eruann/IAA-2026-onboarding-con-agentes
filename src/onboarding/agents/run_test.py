import pytest
from langchain_core.language_models import FakeListChatModel

from onboarding.agents import TurnError, path_text, run_turn


@pytest.mark.usefixtures("no_knowledge")
def test_un_turno_devuelve_respuesta_y_recorrido(fake_llm: FakeListChatModel) -> None:
    result = run_turn("¿Quién es el Jefe de Tesorería?", model=fake_llm)

    # El fake no sabe dar una respuesta con cita: answer_question deriva
    assert result.output.startswith("No encontré")
    assert result.path == ["answer_question"]


def test_la_pantalla_llega_al_coordinador(fake_llm, structured_llm) -> None:
    structured = structured_llm({"kind": "new_quest", "reason": "pide una misión"})

    jefe = run_turn(
        "Armame una misión", screen="manager", model=fake_llm, structured_model=structured
    )

    assert jefe.path == ["generate_quest"]


@pytest.mark.usefixtures("no_knowledge")
def test_desde_el_empleado_no_se_arman_misiones(fake_llm, structured_llm) -> None:
    structured = structured_llm({"kind": "new_quest", "reason": "pide una misión"})

    empleado = run_turn(
        "Armame una misión", screen="employee", model=fake_llm, structured_model=structured
    )

    assert empleado.path == ["answer_question"]


def test_pasa_el_nombre_y_la_conversacion_al_nodo(recording_llm) -> None:
    # generate_quest le pasa al modelo la conversación tal cual (ask_model)
    run_turn(
        "¿y quién lo reemplaza?",
        intent="generate_quest",
        actor_name="Ana",
        history=[("user", "¿Quién es el Jefe de Tesorería?"), ("assistant", "Federico Medina")],
        model=recording_llm,
    )

    system, *rest = recording_llm.seen[0]
    assert "La persona se llama Ana" in system.content
    assert [m.content for m in rest] == [
        "¿Quién es el Jefe de Tesorería?",
        "Federico Medina",
        "¿y quién lo reemplaza?",
    ]


def test_si_falla_dice_en_que_nodo_y_guarda_el_error_original(failing_llm) -> None:
    with pytest.raises(TurnError) as failure:
        run_turn("¿Quién es el Jefe de Tesorería?", intent="generate_quest", model=failing_llm)

    assert failure.value.path == []
    assert failure.value.failed_node == "generate_quest"
    assert isinstance(failure.value.__cause__, RuntimeError)


def test_el_recorrido_dice_hasta_donde_llego_si_fallo() -> None:
    assert path_text(["answer_question"]) == "Recorrido: Inicio → answer_question → Fin"
    assert path_text([], "answer_question") == "Recorrido: Inicio → answer_question ✗"
