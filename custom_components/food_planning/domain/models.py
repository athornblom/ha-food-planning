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
    # Meal uid -> its ingredients in this item, so they can be taken off again.
    # What was there before anything was added to it has the key "".
    sources: dict[str, list[str]] = field(default_factory=dict)
    # The text the sources were added up to. If it's not the item's text any
    # more, the user has changed it, and it's theirs.
    added_up: str | None = None
    # Written by hand, and enough for these meals: they wait for it.
    waiting: list[str] = field(default_factory=list)
    # Renamed by the user: its spelling is theirs.
    edited: bool = False
    uid: str = field(default_factory=_new_uid)


@dataclass
class Meal:
    """A recipe that has been shopped for (see meals.py)."""

    recipe_uid: str
    # The ingredients that went on the list. Empty: everything was at home.
    texts: list[str] = field(default_factory=list)
    # How many items written by hand it also waits for.
    waits: int = 0
    # Something has been ticked off, so it wasn't just deleted from the list.
    ticked: bool = False
    # Since when everything is bought.
    ready_at: str | None = None
    cooked_at: str | None = None
    # Taken off the list when it was cooked, for undoing that.
    taken: list[str] = field(default_factory=list)
    created: str = ""
    uid: str = field(default_factory=_new_uid)


@dataclass
class Suggestion:
    """A recipe suggested for the week."""

    recipe_uid: str


@dataclass
class WeekPlan:
    """Dinner suggestions for one week."""

    week: str = ""
    created: str | None = None
    dinners: list[Suggestion] = field(default_factory=list)
    # Recipes the user removed this week; not suggested again until next.
    removed: list[str] = field(default_factory=list)


def week_from_dict(data: dict[str, Any] | None) -> WeekPlan:
    """The stored week."""
    if not isinstance(data, dict):
        return WeekPlan()
    plan = from_dict(WeekPlan, data)
    plan.dinners = [
        from_dict(Suggestion, d)
        for d in data.get("dinners", [])
        # 0.17 and earlier also kept ideas without a recipe, and cooked ones.
        if isinstance(d, dict) and d.get("recipe_uid") and not d.get("cooked_at")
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
