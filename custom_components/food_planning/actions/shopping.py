"""What users do with the shopping list."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..const import CONF_MERGE_SHOPPING, DEFAULT_MERGE_SHOPPING
from ..domain.models import Recipe

if TYPE_CHECKING:
    from ..data import FoodPlanningConfigEntry


def merges(entry: FoodPlanningConfigEntry) -> bool:
    """Whether the same product is added up on the shopping list."""
    return bool(entry.options.get(CONF_MERGE_SHOPPING, DEFAULT_MERGE_SHOPPING))


def async_add_recipe_to_shopping(
    entry: FoodPlanningConfigEntry,
    recipe: Recipe,
    *,
    ingredients: list[str] | None = None,
) -> int:
    """Add a recipe's ingredients, or a choice of them.

    The caller saves the store. Returns the number of items added or changed.
    """
    data = entry.runtime_data
    added = data.store.add_recipe_to_shopping(
        recipe, ingredients=ingredients, merge=merges(entry)
    )
    return len(added)


async def async_shop_week(
    entry: FoodPlanningConfigEntry, products: list[str] | None = None
) -> int:
    """Put the week's ingredients on the shopping list.

    products are the rows the user ticked (see WeeklyPlanner.shopping_rows);
    without a choice, everything but staples and what's already on the list.
    Returns the number of items added.
    """
    data = entry.runtime_data
    added = data.planner.add_to_shopping(products, merge=merges(entry))
    await data.store.async_save()
    return len(added)
