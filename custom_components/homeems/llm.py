"""The tools for an AI model behind the voice assistant (see voice.py): there while the voice option is on."""

from __future__ import annotations

from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import intent
from homeassistant.helpers.llm import LLM_API_ASSIST, IntentTool, LLMContext, ToolAnnotations

from .const import DOMAIN
from .voice import INTENT_CHARGE, INTENT_STATUS

TITLES = {INTENT_STATUS: "Ask HomeEMS about the energy", INTENT_CHARGE: "Set how the car charges"}


@callback
def async_get_tools(hass: HomeAssistant, llm_context: LLMContext, api_id: str) -> LLMTools | None:
    if api_id != LLM_API_ASSIST or not llm_context.assistant:
        return None
    tools = [IntentTool(f"{DOMAIN}__{handler.intent_type}", handler, title=TITLES[handler.intent_type], integration=DOMAIN,
                        annotations=ToolAnnotations(idempotent=True, open_world=False))
             for handler in intent.async_get(hass) if handler.intent_type in TITLES]
    return LLMTools(tools=list(tools)) if tools else None
