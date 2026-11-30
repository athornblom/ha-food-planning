"""The recipes and their categories."""

from __future__ import annotations

from typing import Any

from .categories import DEFAULT_CATEGORY_DESCRIPTIONS
from .links import url_key
from .models import RECIPE_SEPARATOR, Recipe, ShoppingItem


class RecipeBook:
    """Saved recipes, and the categories they're filed under."""

    shopping: list[ShoppingItem]

    def __init__(self) -> None:
        """Start empty."""
        self.recipes: list[Recipe] = []
        self.categories: list[str] = []
        # Descriptions the user wrote, by category name; the defaults are
        # in DEFAULT_CATEGORY_DESCRIPTIONS.
        self.category_descriptions: dict[str, str] = {}

    def get_recipe(self, uid: str) -> Recipe | None:
        """Return the recipe with this uid."""
        return next((r for r in self.recipes if r.uid == uid), None)

    def find_recipe(self, key: str) -> Recipe | None:
        """Find a recipe by uid or, case-insensitively, by title."""
        if recipe := self.get_recipe(key):
            return recipe
        wanted = key.strip().casefold()
        return next((r for r in self.recipes if r.title.casefold() == wanted), None)

    def find_recipe_by_url(self, url: str | None) -> Recipe | None:
        """A recipe imported from the same page, if any."""
        if not url:
            return None
        key = url_key(url)
        return next(
            (r for r in self.recipes if r.source_url and url_key(r.source_url) == key),
            None,
        )

    def add_recipe(self, recipe: Recipe) -> None:
        """Add a recipe at the top of the list."""
        self.recipes.insert(0, recipe)

    def update_recipe(self, uid: str, changes: dict[str, Any]) -> Recipe | None:
        """Apply edited fields to a recipe. Returns None if it doesn't exist."""
        recipe = self.get_recipe(uid)
        if recipe is None:
            return None
        old_title = recipe.title
        for key in (
            "title",
            "servings",
            "ingredients",
            "steps",
            "notes",
            "source_url",
            "total_minutes",
        ):
            if key in changes:
                setattr(recipe, key, changes[key])
        if "total_minutes" in changes:
            recipe.time_checked = True
        if "categories" in changes:
            recipe.categories = self.normalize_categories(changes["categories"])
        if recipe.title != old_title:
            # Keep the recipe names under list items in step.
            for item in self.shopping:
                if recipe.uid in item.recipe_uids and item.description:
                    item.description = RECIPE_SEPARATOR.join(
                        recipe.title if name == old_title else name
                        for name in item.description.split(RECIPE_SEPARATOR)
                    )
        return recipe

    def normalize_categories(self, names: list[str], *, add: bool = False) -> list[str]:
        """Map names to known categories (case-insensitively), in list order.

        Unknown names are added to the category list when add is True and
        dropped otherwise (e.g. ones the AI made up).
        """
        known = {c.casefold(): c for c in self.categories}
        result: list[str] = []
        for name in names:
            name = name.strip()
            if not name:
                continue
            if (match := known.get(name.casefold())) is None:
                if not add:
                    continue
                self.categories.append(name)
                match = known[name.casefold()] = name
            if match not in result:
                result.append(match)
        return result

    def category_description(self, name: str) -> str:
        """What a category means: the user's text, or the default one."""
        if (text := self.category_descriptions.get(name)) is not None:
            return text
        return DEFAULT_CATEGORY_DESCRIPTIONS.get(name.casefold(), "")

    def describe_categories(self) -> str:
        """The category list for an AI prompt, one per line with meanings."""
        if not self.categories:
            return "(none)"
        return "\n".join(
            f"- {name}: {text}"
            if (text := self.category_description(name))
            else f"- {name}"
            for name in self.categories
        )

    def set_categories(
        self,
        names: list[str],
        renames: dict[str, str] | None = None,
        descriptions: dict[str, str] | None = None,
    ) -> None:
        """Replace the category list; removed ones are taken off recipes.

        renames maps old names to new ones, so recipes keep a renamed
        category. A name that only changes case keeps its recipes too.
        """
        renamed = {old.casefold(): new.strip() for old, new in (renames or {}).items()}
        for recipe in self.recipes:
            recipe.categories = [
                renamed.get(c.casefold(), c) for c in recipe.categories
            ]
        new: list[str] = []
        for name in names:
            if (name := name.strip()) and name.casefold() not in {
                n.casefold() for n in new
            }:
                new.append(name)
        by_folded = {n.casefold(): n for n in new}
        for recipe in self.recipes:
            recipe.categories = [
                by_folded[c.casefold()]
                for c in recipe.categories
                if c.casefold() in by_folded
            ]
        self.categories = new
        # Keep descriptions of kept and renamed categories; store only the
        # ones that differ from the default.
        old_descriptions = self.category_descriptions
        reverse = {v.casefold(): k for k, v in (renames or {}).items()}
        result: dict[str, str] = {}
        for name in new:
            if descriptions is not None and name in descriptions:
                text = " ".join(descriptions[name].split())
            else:
                old = reverse.get(name.casefold(), name)
                if (text := old_descriptions.get(old)) is None:
                    continue
            if text != DEFAULT_CATEGORY_DESCRIPTIONS.get(name.casefold(), ""):
                result[name] = text
        self.category_descriptions = result
