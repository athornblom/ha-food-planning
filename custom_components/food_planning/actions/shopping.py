"""What users do with the shopping list."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.util import dt as dt_util

from ..const import (
    CONF_MERGE_SHOPPING,
    CONF_SORT_SHOPPING,
    DEFAULT_MERGE_SHOPPING,
    DEFAULT_SORT_SHOPPING,
)
from ..domain.models import Recipe

if TYPE_CHECKING:
    from ..data import FoodPlanningConfigEntry


async def async_shop(
    entry: FoodPlanningConfigEntry,
    recipes: list[Recipe],
    *,
    products: list[str] | None = None,
    ingredients: list[str] | None = None,
) -> int:
    """Shop for recipes: put their ingredients on the list.

    products are the rows the user ticked (see Meals.shopping_rows), and
    ingredients a choice by exact text, for one recipe. Without either, all
    but staples. Returns how many ingredients went on the list.
    """
    store = entry.runtime_data.store
    now = dt_util.now()
    merge = bool(entry.options.get(CONF_MERGE_SHOPPING, DEFAULT_MERGE_SHOPPING))
    if ingredients is not None:
        added = store.shop_ingredients(recipes[0], ingredients, now, merge=merge)
    else:
        added = store.shop(recipes, now, products=products, merge=merge)
    if entry.options.get(CONF_SORT_SHOPPING, DEFAULT_SORT_SHOPPING):
        store.sort_shopping()
    await store.async_save()
    return added
