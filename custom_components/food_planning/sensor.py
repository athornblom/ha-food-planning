"""Sensors: cooking timers, recipes and Veckans middagar.

Everything is worked out from data the integration already has; no
sensor calls the AI or the internet. Optional modules add their own
sensors through the runtime data's entity hooks.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .data import FoodPlanningConfigEntry, async_add_hooked_entities
from .entity import FoodPlanningEntity
from .sources.images import image_url
from .suggestions import QUICK_MINUTES
from .timers import STATUS_FINISHED, STATUS_RUNNING

PARALLEL_UPDATES = 0
MAX_ITEMS = 30


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FoodPlanningConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    entities: list[SensorEntity] = [
        NextTimerSensor(entry),
        RecipesSensor(entry),
        LastCookedSensor(entry),
    ]
    entities += [
        WeeklyDinnersSensor(entry),
        DinnerTonightSensor(entry),
        WeekToBuySensor(entry),
    ]
    async_add_entities(entities)
    async_add_hooked_entities(entry, "sensor", async_add_entities)


class NextTimerSensor(FoodPlanningEntity, SensorEntity):
    """The end time of the running timer that ends first.

    Unknown when no timer is running. The "timers" attribute lists all
    timers (running, paused and finished-but-not-dismissed).
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry: FoodPlanningConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(entry, "sensor", "next_timer")

    async def async_added_to_hass(self) -> None:
        """Update whenever the timers change."""
        self.async_on_remove(
            self._data.timers.async_add_listener(self.async_write_ha_state)
        )

    @property
    def native_value(self) -> datetime | None:
        """Return when the next timer ends."""
        return self._data.timers.next_end()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return all timers, soonest first."""
        now = dt_util.utcnow()
        timers = sorted(
            self._data.timers.timers,
            key=lambda t: (t.status != STATUS_FINISHED, t.seconds_left(now)),
        )
        nxt = next((t for t in timers if t.status == STATUS_RUNNING), None)
        return {
            "label": nxt.label if nxt else None,
            "recipe": nxt.recipe if nxt else None,
            "timers": [t.as_json(now) for t in timers],
        }


class RecipesSensor(FoodPlanningEntity, SensorEntity):
    """How many recipes there are, per category."""

    _attr_native_unit_of_measurement = "st"

    def __init__(self, entry: FoodPlanningConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(entry, "sensor", "recipes")

    @property
    def native_value(self) -> int:
        """Return the number of recipes."""
        return len(self._data.store.recipes)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return counts per category, quick ones and the newest."""
        store = self._data.store
        return {
            "categories": {
                c: sum(c in r.categories for r in store.recipes)
                for c in store.categories
            },
            "quick": sum(
                bool(r.total_minutes and r.total_minutes <= QUICK_MINUTES)
                for r in store.recipes
            ),
            "latest": store.recipes[0].title if store.recipes else None,
        }


class LastCookedSensor(FoodPlanningEntity, SensorEntity):
    """When a recipe was last marked as cooked, and which."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry: FoodPlanningConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(entry, "sensor", "last_cooked")

    @property
    def native_value(self) -> datetime | None:
        """Return when."""
        cooked = self._data.store.cooked
        return dt_util.parse_datetime(cooked[-1]["at"]) if cooked else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the recipe, and how many were cooked this week."""
        store = self._data.store
        if not store.cooked:
            return {}
        last = store.cooked[-1]
        recipe = store.get_recipe(last["uid"])
        today = dt_util.start_of_local_day()
        monday = today - timedelta(days=today.weekday())
        return {
            "title": recipe.title if recipe else None,
            "uid": last["uid"],
            "cooked_this_week": sum(
                (at := dt_util.parse_datetime(c["at"])) is not None and at >= monday
                for c in store.cooked
            ),
        }


class WeeklyDinnersSensor(FoodPlanningEntity, SensorEntity):
    """How many dinners are bought and can be cooked."""

    _attr_native_unit_of_measurement = "st"

    def __init__(self, entry: FoodPlanningConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(entry, "sensor", "weekly_dinners")

    @property
    def native_value(self) -> int:
        """Return how many."""
        return len(self._data.store.ready_meals())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return them, what's being shopped for, and the suggestions."""
        data = self._data.planner.as_json()
        return {
            "ready": [
                {k: m[k] for k in ("title", "recipe_uid", "ready_at")}
                for m in data["ready"]
            ],
            "on_list": [
                {k: m[k] for k in ("title", "recipe_uid", "bought", "count")}
                for m in data["on_list"]
            ],
            "suggestions": [
                {k: s[k] for k in ("title", "recipe_uid", "reason")}
                for s in data["suggestions"]
            ],
        }


class DinnerTonightSensor(FoodPlanningEntity, SensorEntity):
    """The best of what's bought for today."""

    def __init__(self, entry: FoodPlanningConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(entry, "sensor", "dinner_tonight")

    async def async_added_to_hass(self) -> None:
        """Also update at midnight: weekdays prefer quick dinners."""
        await super().async_added_to_hass()

        @callback
        def _midnight(_now: datetime) -> None:
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_time_change(self.hass, _midnight, hour=0, minute=0, second=5)
        )

    @property
    def native_value(self) -> str | None:
        """Return the recipe title."""
        recipe = self._data.planner.tonight()
        return recipe.title if recipe else None

    @property
    def entity_picture(self) -> str | None:
        """Return the recipe's picture."""
        recipe = self._data.planner.tonight()
        if recipe is None:
            return None
        return image_url(recipe.image) if recipe.image else recipe.image_url

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return details for cards and Assist."""
        recipe = self._data.planner.tonight()
        if recipe is None:
            return {}
        return {
            "uid": recipe.uid,
            "total_minutes": recipe.total_minutes,
            "left": len(self._data.store.ready_meals()),
        }


class WeekToBuySensor(FoodPlanningEntity, SensorEntity):
    """Ingredients left to buy for the recipes that are being shopped for."""

    _attr_native_unit_of_measurement = "st"

    def __init__(self, entry: FoodPlanningConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(entry, "sensor", "week_to_buy")

    def _left(self) -> list[str]:
        store = self._data.store
        return [t for m, _ in store.meals_on_list() for t in store.still_to_buy(m)]

    @property
    def native_value(self) -> int:
        """Return how many."""
        return len(self._left())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the items."""
        return {"items": self._left()[:MAX_ITEMS]}
