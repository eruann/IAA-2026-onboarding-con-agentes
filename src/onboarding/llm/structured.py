# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Salida estructurada con lugar para razonar.

Lo usa toda llamada que le pide al modelo datos con forma fija (json_schema).
"""

from langchain_core.language_models import BaseChatModel

# El razonamiento cuenta en el tope de salida. Con 1024 (el de get_chat_model), los
# modelos que razonan (Haiku 5.5 por OpenRouter lo hace solo, sin que se lo pidan;
# los gratis que elige el selector Auto, a propósito) a veces gastan todo pensando y
# no les queda lugar para el JSON: la llamada falla por largo. Subir el tope de
# entrada no sirve: a otros modelos (deepseek, qwen) OpenRouter les da un
# razonamiento proporcional al tope, y con más tope razonan más y fallan más. Por
# eso se reintenta solo si falla.
OUTPUT_TOKENS = 4096


def with_output_room(model: BaseChatModel) -> BaseChatModel:
    """El mismo modelo con lugar para razonar y escribir la respuesta estructurada
    (`OUTPUT_TOKENS`). Si ya tiene más (Claude directo arranca en 16000) o no tiene
    tope, queda como está. Solo para esta llamada: no cambia el modelo de los demás."""
    current = getattr(model, "max_tokens", None)
    if isinstance(current, int) and current < OUTPUT_TOKENS:
        return model.model_copy(update={"max_tokens": OUTPUT_TOKENS})
    return model


def invoke_structured(model: BaseChatModel, schema: dict, messages: list):
    """La salida estructurada (json_schema) del modelo. Si la respuesta no entra en el
    tope de salida, se repite una vez con más lugar (`with_output_room`). El error se
    reconoce por el nombre de la clase, como en ui/errors.py: sin importar el SDK.

    Un modelo que no sabe devolver datos con forma fija (el `fake`) tira
    `NotImplementedError`, igual que `with_structured_output`."""
    try:
        return model.with_structured_output(schema, method="json_schema").invoke(messages)
    except Exception as error:
        roomier = with_output_room(model)
        if type(error).__name__ != "LengthFinishReasonError" or roomier is model:
            raise
        return roomier.with_structured_output(schema, method="json_schema").invoke(messages)
