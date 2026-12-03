# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Acceso al modelo. Ningún otro módulo instancia un cliente por su cuenta."""

from onboarding.llm.catalog import ModelCatalog, ModelOption, model_catalog
from onboarding.llm.factory import get_chat_model, get_embeddings, get_structured_model
from onboarding.llm.prompts import load_prompt
from onboarding.llm.structured import OUTPUT_TOKENS, invoke_structured, with_output_room

__all__ = [
    "OUTPUT_TOKENS",
    "ModelCatalog",
    "ModelOption",
    "get_chat_model",
    "get_embeddings",
    "get_structured_model",
    "invoke_structured",
    "load_prompt",
    "model_catalog",
    "with_output_room",
]
