"""Downloadable diagnostics: counts only, no recipes, items or prompts."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .ai.usage import get_usage
from .data import FoodPlanningConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: FoodPlanningConfigEntry
) -> dict[str, Any]:
    """Return how much the AI has been used, and how much data there is."""
    store = entry.runtime_data.store
    return {
        "ai_usage_since_restart": get_usage(hass.data).as_dict(),
        "recipes": len(store.recipes),
        "product_names": len(store.names),
        "lists": {name: len(items) for name, items in store.lists.items()},
    }
