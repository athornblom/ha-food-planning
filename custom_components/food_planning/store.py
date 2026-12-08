"""Loading and saving. The rules are in domain/."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from typing import Any, Self

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import STORAGE_KEY, STORAGE_VERSION
from .domain.categories import DEFAULT_CATEGORIES
from .domain.meals import Meals
from .domain.models import (
    MAX_COOKED,
    RECIPE_SEPARATOR,
    SHOPPING,
    Meal,
    Recipe,
    WeekPlan,
    from_dict,
    shopping_item_from_dict,
    week_from_dict,
)
from .domain.sections import SECTIONS

# Versions up to 0.16 kept a list of what's at home. Its items are saved
# here when it's found, before the data is saved without it.
PANTRY_BACKUP_KEY = f"{STORAGE_KEY}.pantry_backup"


async def _async_back_up_pantry(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """Save the old At home items. Raises if that fails, so they aren't lost."""
    if not (items := data.get("pantry")):
        return
    backup: Store[dict[str, Any]] = Store(
        hass, STORAGE_VERSION, PANTRY_BACKUP_KEY, private=True
    )
    snapshots = (await backup.async_load() or {}).get("snapshots", [])
    if any(s["items"] == items for s in snapshots):
        return
    snapshots.append({"saved_at": dt_util.utcnow().isoformat(), "items": items})
    await backup.async_save({"snapshots": snapshots})


def _times(data: Any) -> list[dict[str, str]]:
    return [
        c
        for c in data or []
        if isinstance(c, dict) and isinstance(c.get("uid"), str) and c.get("at")
    ][-MAX_COOKED:]


class FoodPlanningStore(Meals):
    """Everything that is stored, and telling listeners when it changes."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the store."""
        super().__init__()
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY, private=True
        )
        # "sv" or "en": the defaults and the texts the app writes itself.
        self.language = "sv"
        self.week = WeekPlan()
        self._listeners: list[Callable[[], None]] = []

    @classmethod
    async def async_create(
        cls, hass: HomeAssistant, default_language: str = "sv"
    ) -> Self:
        """Create a store and load its saved data."""
        store = cls(hass)
        store.language = default_language
        data = await store._store.async_load() or {}
        await _async_back_up_pantry(hass, data)
        store.staples = [s for s in data.get("staples") or [] if isinstance(s, str)]
        store.categories = list(
            data.get("categories")
            or DEFAULT_CATEGORIES.get(default_language, DEFAULT_CATEGORIES["sv"])
        )
        store.category_descriptions = {
            k: v
            for k, v in (data.get("category_descriptions") or {}).items()
            if isinstance(k, str) and isinstance(v, str)
        }
        store.recipes = [from_dict(Recipe, r) for r in data.get("recipes", [])]
        store.names = {
            k: v
            for k, v in (data.get("names") or {}).items()
            if isinstance(k, str) and isinstance(v, str)
        }
        store.spellings = {
            k: v
            for k, v in (data.get("spellings") or {}).items()
            if isinstance(k, str) and isinstance(v, str)
        }
        store.sections = {
            k: v
            for k, v in (data.get("sections") or {}).items()
            if isinstance(k, str) and v in SECTIONS
        }
        store.lists[SHOPPING] = [
            shopping_item_from_dict(i) for i in data.get(SHOPPING, [])
        ]
        store.week = week_from_dict(data.get("week"))
        store.cooked = _times(data.get("cooked"))
        store.assumed = _times(data.get("assumed"))
        store.meals = [
            from_dict(Meal, m)
            for m in data.get("meals") or []
            if isinstance(m, dict) and m.get("recipe_uid")
        ]
        store._link_items_by_name()
        if "meals" not in data:
            store.meals_from_items(dt_util.now())
        store.refresh(dt_util.now())
        return store

    def _link_items_by_name(self) -> None:
        """Link items to recipes named in their description.

        Items from version 0.3 and earlier only remember one recipe, even
        after duplicates from several recipes were merged into them.
        """
        by_title = {r.title: r for r in self.recipes}
        for item in self.shopping:
            for name in (item.description or "").split(RECIPE_SEPARATOR):
                recipe = by_title.get(name.strip())
                if recipe and recipe.uid not in item.recipe_uids:
                    item.recipe_uids.append(recipe.uid)

    async def async_save(self) -> None:
        """Persist all data and notify listeners."""
        self.refresh(dt_util.now())
        await self._store.async_save(
            {
                "recipes": [asdict(r) for r in self.recipes],
                "categories": self.categories,
                "category_descriptions": self.category_descriptions,
                "names": self.names,
                "sections": self.sections,
                "spellings": self.spellings,
                "week": asdict(self.week),
                "cooked": self.cooked,
                "assumed": self.assumed,
                "meals": [asdict(m) for m in self.meals],
                "staples": self.staples,
                **{
                    name: [asdict(i) for i in items]
                    for name, items in self.lists.items()
                },
            }
        )
        for listener in list(self._listeners):
            listener()

    async def async_remove(self) -> None:
        """Delete the storage file."""
        await self._store.async_remove()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call listener after every save. Returns a function that unsubscribes."""
        self._listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove
