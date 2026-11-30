"""What users do with recipes: import, delete, cook."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from ..ai.answers import parse_named
from ..ai.extract import async_extract_recipe
from ..ai.products import MAX_KNOWN_NAMES
from ..const import CONF_AI_TASK_ENTITY, CONF_LANGUAGE, DEFAULT_LANGUAGE, DOMAIN
from ..domain.models import Recipe, name_key
from ..domain.sections import SECTIONS
from ..sources.images import async_delete_image, async_save_image
from ..sources.page import RecipeSource, async_fetch_source
from ..store import FoodPlanningStore
from ..suggestions import EVENT_COOKED
from .shopping import async_shop

if TYPE_CHECKING:
    from ..data import FoodPlanningConfigEntry


async def async_import_recipe(
    hass: HomeAssistant,
    entry: FoodPlanningConfigEntry,
    *,
    url: str | None = None,
    text: str | None = None,
    add_to_shopping_list: bool = False,
) -> tuple[Recipe, bool]:
    """Fetch, extract and store a recipe from a URL or pasted text.

    Returns the recipe and whether it is new. A link that was imported
    before returns the saved recipe instead, without asking the AI again.
    """
    store = entry.runtime_data.store
    if url:
        if existing := store.find_recipe_by_url(url):
            return existing, False
        source = await async_fetch_source(hass, url.strip())
        # Short links (vm.tiktok.com) only match after the redirect.
        if existing := store.find_recipe_by_url(source.url):
            return existing, False
    elif text and text.strip():
        source = RecipeSource(text=text.strip())
    else:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="missing_input"
        )

    extracted = await async_extract_recipe(
        hass,
        source,
        language=entry.options.get(CONF_LANGUAGE, DEFAULT_LANGUAGE),
        ai_task_entity=entry.options.get(CONF_AI_TASK_ENTITY),
        categories=store.describe_categories(),
        known=store.relevant_names([source.text], MAX_KNOWN_NAMES),
        sections=list(SECTIONS),
    )
    recipe = Recipe(
        title=extracted.title,
        ingredients=extracted.ingredients,
        steps=extracted.steps,
        servings=extracted.servings,
        notes=extracted.notes,
        source_url=source.url,
        image_url=source.image_url,
        categories=entry.runtime_data.store.normalize_categories(extracted.categories),
        total_minutes=extracted.total_minutes,
        time_checked=True,
    )
    recipe.image = await async_save_image(hass, recipe.uid, source.image_url)

    # Someone may have imported the same link while the AI was working.
    if existing := store.find_recipe_by_url(recipe.source_url):
        await async_delete_image(hass, recipe.image)
        return existing, False
    _remember_products(store, recipe, extracted.products)
    data = entry.runtime_data
    data.store.add_recipe(recipe)
    if add_to_shopping_list:
        await async_shop(entry, [recipe])
    await data.store.async_save()
    return recipe, True


def _remember_products(
    store: FoodPlanningStore, recipe: Recipe, lines: list[str]
) -> None:
    """Keep the import's product names. A mismatch is left for the namer."""
    if len(lines) != len(recipe.ingredients):
        return
    numbered = [f"{n} | {line}" for n, line in enumerate(lines, 1)]
    for index, (name, section) in parse_named(numbered).items():
        # A line of just a name, or with a made-up section, isn't an answer.
        if lines[index].rpartition("|")[2].strip(" \"'").casefold() not in SECTIONS:
            continue
        key = name_key(recipe.ingredients[index])
        store.names.setdefault(key, name)
        store.sections.setdefault(key, section)


async def async_delete_recipe(
    hass: HomeAssistant, entry: FoodPlanningConfigEntry, uid: str
) -> bool:
    """Delete a recipe and its saved image. Returns False if it didn't exist."""
    store = entry.runtime_data.store
    recipe = store.delete_recipe(uid)
    if recipe is None:
        return False
    await store.async_save()
    await async_delete_image(hass, recipe.image)
    return True


async def async_mark_cooked(
    hass: HomeAssistant, entry: FoodPlanningConfigEntry, recipe: Recipe
) -> None:
    """Remember a cooked recipe, and end its meal."""
    data = entry.runtime_data
    recorded = data.store.mark_cooked(recipe, dt_util.now())
    await data.store.async_save()
    if recorded:
        data.planner.fire(EVENT_COOKED, {"recipe": recipe.title, "uid": recipe.uid})
