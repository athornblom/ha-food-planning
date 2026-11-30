"""Runtime data, shared by the entities, actions and APIs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

from .ai.products import ProductNamer
from .const import DOMAIN
from .offer_lookup import OfferLookup
from .store import FoodPlanningStore
from .suggestions import Suggestions
from .timers import TimerManager

_LOGGER = logging.getLogger(__name__)


type FoodPlanningConfigEntry = ConfigEntry[FoodPlanningData]


@dataclass
class FoodPlanningData:
    """Everything the integration's entity, services and API share."""

    store: FoodPlanningStore
    # Gives new ingredients and items a product name.
    namer: ProductNamer
    # Cooking timers.
    timers: TimerManager
    # What to cook this week.
    planner: Suggestions
    # Set by the optional offers module while it's turned on.
    offers: OfferLookup | None = None
    # Entity factories added by optional modules, by platform: called by
    # the core platforms with their async_add_entities.
    entity_hooks: dict[str, list[Callable[[Callable[..., Any]], None]]] = field(
        default_factory=dict
    )


def async_add_hooked_entities(
    entry: FoodPlanningConfigEntry, platform: str, add: Callable[..., Any]
) -> None:
    """Add the entities optional modules registered for a platform.

    A module that fails here is logged and skipped, never fails the core.
    """
    for hook in entry.runtime_data.entity_hooks.get(platform, []):
        try:
            hook(add)
        except Exception:
            _LOGGER.exception(
                "Could not add %s entities of an optional module", platform
            )


def loaded_entry(hass: HomeAssistant) -> FoodPlanningConfigEntry | None:
    """The config entry, when it's loaded."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry
    return None
