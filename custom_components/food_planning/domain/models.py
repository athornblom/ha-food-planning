"""What is stored: recipes, shopping items and the week's plan."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

STATUS_NEEDS_ACTION = "needs_action"


STATUS_COMPLETED = "completed"


SHOPPING = "shopping"


# Joins the recipe names shown under a shopping item.
RECIPE_SEPARATOR = " · "


def name_key(text: str) -> str:
    """How an item's text is looked up in the product names (see names)."""
    return " ".join(text.casefold().split())


# Product name for ingredients that never need to be bought: water, salt,
# pepper and optional ones ("till servering", "efter smak").
ALWAYS_AVAILABLE = "-"


def _new_uid() -> str:
    return uuid4().hex


def from_dict[T](cls: type[T], data: dict[str, Any]) -> T:
    """Build a dataclass from stored data, ignoring unknown keys."""
    names = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    return cls(**{k: v for k, v in data.items() if k in names})


@dataclass
class Recipe:
    """A stored recipe."""

    title: str
    ingredients: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    servings: str | None = None
    notes: str | None = None
    source_url: str | None = None
    # Remote image the recipe came with, and the local copy saved at import
    # (a file name in the images folder). The local copy is preferred:
    # remote links, e.g. TikTok's, can expire.
    image_url: str | None = None
    image: str | None = None
    # When saving the image failed: don't try again before this time.
    image_retry_after: str | None = None
    categories: list[str] = field(default_factory=list)
    # Total time from start to served, in minutes: from the source, or
    # estimated by the AI. time_checked is set once it has been looked up,
    # so recipes saved before times existed get one estimate, and a time
    # the user cleared isn't estimated again.
    total_minutes: int | None = None
    time_checked: bool = False
    uid: str = field(default_factory=_new_uid)
    created: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class ShoppingItem:
    """An item on the shopping list."""

    summary: str
    status: str = STATUS_NEEDS_ACTION
    # Which recipe(s) the item is for: names shown under the item, and uids
    # used to tell when everything for a recipe has been bought.
    description: str | None = None
    recipe_uids: list[str] = field(default_factory=list)
    # Recipe uid -> its ingredients in this item, so adding the recipe again
    # doesn't add them twice.
    # What was there before anything was added to it has the key "".
    sources: dict[str, list[str]] = field(default_factory=dict)
    # The text the sources were added up to. If it's not the item's text any
    # more, the user has changed it, and it's theirs.
    added_up: str | None = None
    uid: str = field(default_factory=_new_uid)


@dataclass
class WeekDinner:
    """A dinner in the week's plan: a saved recipe, or a new idea."""

    recipe_uid: str | None = None
    # Only for ideas (no saved recipe): what to search for.
    title: str | None = None
    reason: str | None = None
    # Kept when the plan is made again: pinned by the user, or added by
    # them. rolled_over: kept from last week.
    pinned: bool = False
    added: bool = False
    rolled_over: bool = False
    cooked_at: str | None = None
    # Ingredients put on the shopping list for this dinner, and those the user
    # said they have. Neither is asked about again.
    shopped: list[str] = field(default_factory=list)
    have: list[str] = field(default_factory=list)


@dataclass
class WeekPlan:
    """Dinner suggestions for one week. Not a schedule: no days."""

    week: str = ""
    created: str | None = None
    dinners: list[WeekDinner] = field(default_factory=list)
    # Recipes the user removed this week; not suggested again until next.
    removed: list[str] = field(default_factory=list)


def week_from_dict(data: dict[str, Any] | None) -> WeekPlan:
    if not isinstance(data, dict):
        return WeekPlan()
    plan = from_dict(WeekPlan, data)
    plan.dinners = [
        from_dict(WeekDinner, d) for d in data.get("dinners", []) if isinstance(d, dict)
    ]
    return plan


# Cooked recipes remembered, newest last.
MAX_COOKED = 300


def shopping_item_from_dict(data: dict[str, Any]) -> ShoppingItem:
    item = from_dict(ShoppingItem, data)
    # Version 0.3 and earlier stored a single recipe_uid.
    if not item.recipe_uids and data.get("recipe_uid"):
        item.recipe_uids = [data["recipe_uid"]]
    return item
