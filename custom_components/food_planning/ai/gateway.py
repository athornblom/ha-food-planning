"""The only place that calls the AI."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceNotFound

from ..errors import error
from .usage import get_usage

_LOGGER = logging.getLogger(__name__)


async def async_generate_data(
    hass: HomeAssistant,
    *,
    task_name: str,
    instructions: str,
    structure: dict[str, Any],
    ai_task_entity: str | None,
) -> dict[str, Any]:
    """Run ai_task.generate_data and return its structured data."""
    service_data: dict[str, Any] = {
        "task_name": task_name,
        "instructions": instructions,
        "structure": structure,
    }
    if ai_task_entity:
        service_data["entity_id"] = ai_task_entity
    usage = get_usage(hass.data).started(task_name, instructions)
    _LOGGER.debug("AI call: %s, %d characters", task_name, len(instructions))
    try:
        response = await hass.services.async_call(
            "ai_task",
            "generate_data",
            service_data,
            blocking=True,
            return_response=True,
        )
    except ServiceNotFound as err:
        usage.failures += 1
        raise error("ai_task_missing") from err
    except Exception:
        usage.failures += 1
        raise

    data = (response or {}).get("data")
    if not isinstance(data, dict):
        usage.failures += 1
        raise error("ai_task_bad_response")
    return data
