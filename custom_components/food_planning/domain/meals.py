"""Meals: recipes that have been shopped for, until they're cooked.

På listan -> Inhandlat -> Lagad. Nothing here needs looking after: a meal is
bought when none of its ingredients is left to buy on the shopping list, and
one nobody marks as cooked goes away by itself.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .models import (
    ALWAYS_AVAILABLE,
    MAX_COOKED,
    STATUS_COMPLETED,
    Meal,
    Recipe,
    ShoppingItem,
    name_key,
)
from .quantities import parse, total
from .recipe_book import RecipeBook
from .sections import SECTIONS
from .shopping_list import ShoppingList
from .words import same_product

# A bought meal is taken for cooked after this long.
KEEP_READY = timedelta(days=10)
# How long marking a meal as cooked can be undone with its ingredients.
KEEP_COOKED = timedelta(days=1)


def _add_up(texts: list[str]) -> str:
    """The amounts added up; different kinds of a product listed."""
    groups: list[list[str]] = []
    for text in texts:
        name = parse(text).name
        for group in groups:
            if same_product(parse(group[0]).name, name):
                group.append(text)
                break
        else:
            groups.append([text])
    return " + ".join(total(g) for g in groups)


class Meals(RecipeBook, ShoppingList):
    """From shopping for a recipe to having cooked it."""

    def __init__(self) -> None:
        """Start empty."""
        RecipeBook.__init__(self)
        ShoppingList.__init__(self)
        self.meals: list[Meal] = []
        # [{"uid": recipe uid, "at": ISO time}], oldest first.
        self.cooked: list[dict[str, str]] = []
        # The same, for bought meals nobody marked as cooked.
        self.assumed: list[dict[str, str]] = []

    # Reading

    def meal_for(self, recipe_uid: str) -> Meal | None:
        """The recipe's meal that isn't cooked yet, if any."""
        return next(
            (
                m
                for m in self.meals
                if m.recipe_uid == recipe_uid and m.cooked_at is None
            ),
            None,
        )

    def _with_recipes(self, ready: bool) -> list[tuple[Meal, Recipe]]:
        return [
            (meal, recipe)
            for meal in self.meals
            if meal.cooked_at is None
            and (meal.ready_at is not None) == ready
            and (recipe := self.get_recipe(meal.recipe_uid))
        ]

    def ready_meals(self) -> list[tuple[Meal, Recipe]]:
        """What's bought and can be cooked, oldest first."""
        return sorted(self._with_recipes(True), key=lambda m: m[0].ready_at or "")

    def meals_on_list(self) -> list[tuple[Meal, Recipe]]:
        """What is being shopped for."""
        return self._with_recipes(False)

    def progress(self, meal: Meal) -> tuple[int, int]:
        """(bought, all) of the ingredients that went on the list."""
        count = len(meal.texts) + meal.waits
        return max(0, count - len(self.still_to_buy(meal))), count

    def last_cooked(self, uid: str) -> str | None:
        """When a recipe was last marked as cooked (ISO time), if ever."""
        return next((c["at"] for c in reversed(self.cooked) if c["uid"] == uid), None)

    def last_eaten(self, uid: str) -> str | None:
        """The same, or when it was taken for cooked."""
        times = [c["at"] for c in self.cooked + self.assumed if c["uid"] == uid]
        return max(times, key=datetime.fromisoformat, default=None)

    # "Have this already?"

    def _rows(self, recipes: list[Recipe]) -> dict[str, dict[str, Any]]:
        rows: dict[str, dict[str, Any]] = {}
        for recipe in recipes:
            for text in recipe.ingredients:
                product = self.product_key(text)
                # Optional ones, water and salt share a name: a row each.
                optional = product == ALWAYS_AVAILABLE
                key = name_key(text) if optional else product
                row = rows.setdefault(
                    key,
                    {
                        "key": key,
                        "buy": [],
                        "covered": [],
                        "recipes": [],
                        "optional": optional,
                        "staple": self.is_staple(text),
                        "section": self.product_section(text),
                    },
                )
                covered = self.on_list_by_hand(text)
                row["covered" if covered else "buy"].append((recipe, text))
                if recipe.title not in row["recipes"]:
                    row["recipes"].append(recipe.title)
        return rows

    def shopping_rows(self, recipes: list[Recipe]) -> list[dict[str, Any]]:
        """What the recipes need, one row per product, to tick and buy.

        A row where all is on the list by hand has "on_list" set. It and
        staples aren't preselected.
        """
        result = []
        for row in self._rows(recipes).values():
            texts = [text for _recipe, text in row["buy"] or row["covered"]]
            result.append(
                {k: v for k, v in row.items() if k not in ("buy", "covered")}
                | {"text": _add_up(texts), "on_list": not row["buy"]}
            )
        order = list(SECTIONS)
        return sorted(
            result,
            key=lambda r: (
                order.index(r["section"]) if r["section"] in order else len(order)
            ),
        )

    # Changing

    def shop(
        self,
        recipes: list[Recipe],
        now: datetime,
        *,
        products: list[str] | None = None,
        merge: bool = True,
    ) -> int:
        """Shop for recipes: their meals start, or start again.

        products are the keys of the rows to buy; without it, all that would
        be preselected. Returns how many ingredients went on the list.
        """
        recipes = list({r.uid: r for r in recipes}.values())
        chosen: dict[str, list[str]] = {r.uid: [] for r in recipes}
        waits: dict[str, list[ShoppingItem]] = {r.uid: [] for r in recipes}
        for row in self._rows(recipes).values():
            if products is None:
                entries = [] if row["staple"] else row["buy"]
            elif row["key"] in products:
                entries = row["buy"] or row["covered"]
            else:
                entries = []
            for recipe, text in entries:
                chosen[recipe.uid].append(text)
            if not row["staple"]:
                for entry in row["covered"]:
                    item = self.on_list_by_hand(entry[1])
                    if item and not any(entry is e for e in entries):
                        waits[entry[0].uid].append(item)
        for recipe in recipes:
            self._start(recipe, chosen[recipe.uid], now, merge, waits[recipe.uid])
        return sum(len(texts) for texts in chosen.values())

    def shop_ingredients(
        self, recipe: Recipe, texts: list[str], now: datetime, *, merge: bool = True
    ) -> int:
        """Shop for chosen ingredients of a recipe, by their exact text."""
        left = list(recipe.ingredients)
        own = []
        for text in texts:
            if text in left:
                left.remove(text)
                own.append(text)
        if own:
            self._start(recipe, own, now, merge)
        return len(own)

    def _start(
        self,
        recipe: Recipe,
        texts: list[str],
        now: datetime,
        merge: bool,
        waits: list[ShoppingItem] | None = None,
    ) -> None:
        old = self.meal_for(recipe.uid)
        edited = self.edited_items(old) if old else []
        self.cancel(recipe.uid)
        meal = Meal(recipe.uid, texts=texts, created=now.isoformat())
        # An item the user changed is still for this, so it isn't added again.
        left = list(texts)
        for item, had in edited:
            mine = []
            for text in had:
                if text in left:
                    left.remove(text)
                    mine.append(text)
            if mine:
                self.keep_for(item, meal, recipe, mine)
        self.meals.append(meal)
        for item in waits or []:
            item.waiting.append(meal.uid)
            meal.waits += 1
        self.put_on_list(meal, recipe, left, merge=merge)
        self.refresh(now)

    def cancel(self, recipe_uid: str) -> bool:
        """Take a meal away, and off the list what isn't bought."""
        if (meal := self.meal_for(recipe_uid)) is None:
            return False
        self.meals.remove(meal)
        self.take_off_list(meal, self.get_recipe(recipe_uid))
        return True

    def refresh(self, now: datetime) -> bool:
        """See what's bought by now. Returns whether anything changed."""
        changed = False
        for meal in list(self.meals):
            if meal.cooked_at is not None:
                if now - datetime.fromisoformat(meal.cooked_at) > KEEP_COOKED:
                    self.meals.remove(meal)
                    changed = True
                continue
            before = (meal.ticked, meal.ready_at)
            left = self.still_to_buy(meal)
            ticked = any(
                (meal.uid in i.sources or meal.uid in i.waiting)
                and i.status == STATUS_COMPLETED
                for i in self.shopping
            )
            if ticked:
                meal.ticked = True
            elif len(left) >= len(meal.texts) + meal.waits:
                # Ticked by mistake, and unticked again.
                meal.ticked = False
            if left:
                meal.ready_at = None
            elif meal.ticked or not (meal.texts or meal.waits):
                meal.ready_at = meal.ready_at or now.isoformat()
            else:
                # Everything was deleted from the list, nothing bought.
                self.meals.remove(meal)
                changed = True
                continue
            if (
                meal.ready_at
                and now - datetime.fromisoformat(meal.ready_at) >= KEEP_READY
            ):
                self.meals.remove(meal)
                self.assumed.append({"uid": meal.recipe_uid, "at": meal.ready_at})
                del self.assumed[:-MAX_COOKED]
                changed = True
            changed |= before != (meal.ticked, meal.ready_at)
        return changed

    def mark_cooked(self, recipe: Recipe, now: datetime) -> bool:
        """Remember that a recipe was cooked, and end its meal.

        Cooking the same recipe twice a day counts once. Returns whether it
        was recorded.
        """
        last = self.last_cooked(recipe.uid)
        again = (
            last is not None
            and datetime.fromisoformat(last).astimezone(now.tzinfo).date() == now.date()
        )
        if not again:
            self.cooked.append({"uid": recipe.uid, "at": now.isoformat()})
            del self.cooked[:-MAX_COOKED]
        if (meal := self.meal_for(recipe.uid)) is not None:
            # Only the latest can be undone.
            self.meals = [
                m
                for m in self.meals
                if m.recipe_uid != recipe.uid or m.cooked_at is None
            ]
            meal.taken = self.take_off_list(meal, recipe)
            meal.cooked_at = now.isoformat()
        return not again

    def unmark_cooked(self, recipe: Recipe, now: datetime) -> bool:
        """Undo the last time a recipe was marked as cooked."""
        last = next((c for c in reversed(self.cooked) if c["uid"] == recipe.uid), None)
        if last is None:
            return False
        self.cooked.remove(last)
        ended = next(
            (
                m
                for m in reversed(self.meals)
                if m.recipe_uid == recipe.uid and m.cooked_at is not None
            ),
            None,
        )
        if ended is not None and self.meal_for(recipe.uid) is None:
            ended.cooked_at = None
            self.put_on_list(ended, recipe, ended.taken)
            ended.taken = []
        self.refresh(now)
        return True

    def delete_recipe(self, uid: str) -> Recipe | None:
        """Delete a recipe and return it, or None if it didn't exist."""
        if (recipe := self.get_recipe(uid)) is None:
            return None
        self.cancel(uid)
        self.meals = [m for m in self.meals if m.recipe_uid != uid]
        self.recipes.remove(recipe)
        return recipe

    def meals_from_items(self, now: datetime) -> None:
        """Start meals for what 0.17 and earlier put on the list."""
        started: dict[str, Meal] = {}
        for item in self.shopping:
            sources: dict[str, list[str]] = {
                k: v for k, v in item.sources.items() if k == ""
            }
            for uid in item.recipe_uids:
                if self.get_recipe(uid) is None:
                    continue
                meal = started.setdefault(uid, Meal(uid, created=now.isoformat()))
                texts = item.sources.get(uid) or [item.summary]
                meal.texts += texts
                sources[meal.uid] = texts
            if len(item.recipe_uids) > 1 and not item.sources:
                # Which part is whose isn't known: never take it apart.
                item.added_up = ""
            item.sources = sources
        self.meals += started.values()
