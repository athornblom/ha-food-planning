"""Persistent storage for recipes and the shopping list."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Self
from urllib.parse import parse_qsl, urlencode, urlparse
from uuid import uuid4

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import STORAGE_KEY, STORAGE_VERSION
from .domain.quantities import parse, total
from .domain.words import product_words, same_product

STATUS_NEEDS_ACTION = "needs_action"
STATUS_COMPLETED = "completed"
# Recipe categories a new install starts with; users add and remove their own.
# No "quick" category: the cooking time and the card's quick filter cover it.
DEFAULT_CATEGORIES = {
    "sv": [
        "Frukost",
        "Middag",
        "Förrätt",
        "Efterrätt",
        "Bakning",
        "Plockmat",
        "Mellanmål",
        "Soppa",
        "Sallad",
        "Vegetariskt",
        "Matlåda",
        "Helg",
    ],
    "en": [
        "Breakfast",
        "Dinner",
        "Starter",
        "Dessert",
        "Baking",
        "Finger food",
        "Snack",
        "Soup",
        "Salad",
        "Vegetarian",
        "Lunch box",
        "Weekend",
    ],
}

# What each default category means, told to the AI so it picks well, with
# examples from each language's own food culture. Keyed by lowercase name;
# users can write their own in the category editor.
_SV_DESCRIPTIONS = {
    "frukost": (
        "Äts på morgonen: gröt, filmjölk eller yoghurt med müsli, ägg, "
        "smörgåsar, frukostbullar, pannkakor."
    ),
    "middag": (
        "En huvudrätt till lunch eller middag: köttbullar med potatis, "
        "pasta, gryta, fiskgratäng, tacos, pyttipanna."
    ),
    "förrätt": (
        "En liten rätt som serveras vid bordet före huvudrätten: toast "
        "skagen, löjromstoast, carpaccio, en liten soppa."
    ),
    "efterrätt": (
        "Något sött efter maten: kladdkaka med grädde, äppelpaj med "
        "vaniljsås, pannacotta, glass, chokladmousse."
    ),
    "bakning": (
        "Bakas av deg eller smet: bröd, kanelbullar, småkakor, mjuka kakor, tårtor."
    ),
    "plockmat": (
        "Smårätter att ställa fram och dela, gärna till dryck, mingel eller "
        "fredagsmys: chips och dipp, ostbricka, oliver, tapas, minipizzor, "
        "nötter, snacks, salt eller sött."
    ),
    "mellanmål": (
        "Något litet och vardagligt för en person mellan måltiderna: "
        "smörgås, knäckebröd med ost, yoghurt, frukt, smoothie. Inte mat "
        "att ställa fram och dela."
    ),
    "soppa": (
        "Soppa eller gryta som äts med sked: ärtsoppa, köttsoppa, fisksoppa, linssoppa."
    ),
    "sallad": (
        "Sallad som måltid eller tillbehör: kycklingsallad, pastasallad, coleslaw."
    ),
    "vegetariskt": "Innehåller inget kött, ingen fågel och ingen fisk.",
    "matlåda": (
        "Håller sig och går bra att värma: bra att laga i stor sats och ta "
        "med till jobbet."
    ),
    "helg": (
        "Tar längre tid eller är lite finare: söndagsstek, långkok, middag "
        "med gäster, högtidsmat."
    ),
}
_EN_DESCRIPTIONS = {
    "breakfast": ("Eaten in the morning: porridge, eggs, pancakes, yoghurt bowls."),
    "dinner": "A main course for lunch or dinner.",
    "starter": ("A small plated dish served at the table before the main course."),
    "dessert": "A sweet dish served after a meal: cake, pie, mousse, ice cream.",
    "baking": "Baked from a dough or batter: bread, buns, cookies, cakes.",
    "finger food": (
        "Bites or small dishes put out to share, often with drinks: dips, "
        "chips, nuts, olives, tapas, party or movie-night snacks."
    ),
    "snack": (
        "A small everyday bite for one person between meals: a sandwich, "
        "yoghurt, fruit, a smoothie. Not food put out to share."
    ),
    "soup": "A soup or stew eaten with a spoon.",
    "salad": "A salad, as a meal or a side.",
    "vegetarian": "Contains no meat, poultry or fish.",
    "lunch box": "Keeps and reheats well: good to cook in bulk and take along.",
    "weekend": "Takes longer or is a bit fancier: for weekends and guests.",
}
DEFAULT_CATEGORY_DESCRIPTIONS = _SV_DESCRIPTIONS | _EN_DESCRIPTIONS

# Store sections in the order a typical Swedish grocery store is walked,
# from the entrance (fruit and vegetables) to the tills. The shopping list
# is sorted by them.
SECTIONS: dict[str, str] = {
    "fruit_veg": "fruit, vegetables, fresh herbs, potatoes",
    "bread": "bread, crispbread, tortillas, bakery",
    "meat": "fresh meat, poultry, mince",
    "deli": "cold cuts, sausages, bacon, ham",
    "fish": "fresh and smoked fish, seafood",
    "dairy": "milk, cream, yoghurt, butter, eggs",
    "cheese": "cheese",
    "chilled": "other chilled food: fresh pasta, tofu, ready meals, dips",
    "pantry": "pasta, rice, flour, canned food, stock, oil, vinegar, sauces",
    "spices": "dried spices and herbs, salt, pepper",
    "baking": "sugar, baking powder, yeast, chocolate for baking",
    "breakfast": "cereal, muesli, oats, jam, honey, coffee, tea",
    "snacks": "crisps, nuts, sweets, biscuits",
    "drinks": "soft drinks, juice, water, beer",
    "frozen": "frozen food, ice cream",
    "household": "household, hygiene, non-food",
    "other": "anything else",
}
DEFAULT_SECTION = "other"

SHOPPING = "shopping"
LISTS = (SHOPPING,)
# Versions up to 0.16 kept a list of what's at home. Its items are saved
# here when it's found, before the data is saved without it.
PANTRY_BACKUP_KEY = f"{STORAGE_KEY}.pantry_backup"
# Joins the recipe names shown under a shopping item.
RECIPE_SEPARATOR = " · "


def name_key(text: str) -> str:
    """How an item's text is looked up in the product names (see names)."""
    return " ".join(text.casefold().split())


# Product name for ingredients that never need to be bought: water, salt,
# pepper and optional ones ("till servering", "efter smak").
ALWAYS_AVAILABLE = "-"


# Query parameters that only track where a link was shared from.
_TRACKING_PARAMS = frozenset(
    {"fbclid", "gclid", "igshid", "si", "mc_cid", "mc_eid", "ref", "share"}
)


def url_key(url: str) -> str:
    """A link without what doesn't change the page, to spot repeat imports.

    Drops the scheme, "www.", a trailing slash, the fragment and tracking
    parameters (TikTok links: every parameter).
    """
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host == "tiktok.com" or host.endswith(".tiktok.com"):
        query = ""
    else:
        query = urlencode(
            [
                (k, v)
                for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                if k.lower() not in _TRACKING_PARAMS
                and not k.lower().startswith("utm_")
            ]
        )
    return f"{host}{parsed.path.rstrip('/')}" + (f"?{query}" if query else "")


def _new_uid() -> str:
    return uuid4().hex


def _from_dict[T](cls: type[T], data: dict[str, Any]) -> T:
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
    created: str = field(default_factory=lambda: dt_util.utcnow().isoformat())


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
    sources: dict[str, list[str]] = field(default_factory=dict)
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


@dataclass
class WeekPlan:
    """Dinner suggestions for one week. Not a schedule: no days."""

    week: str = ""
    created: str | None = None
    dinners: list[WeekDinner] = field(default_factory=list)
    # Recipes the user removed this week; not suggested again until next.
    removed: list[str] = field(default_factory=list)


def _week_from_dict(data: dict[str, Any] | None) -> WeekPlan:
    if not isinstance(data, dict):
        return WeekPlan()
    plan = _from_dict(WeekPlan, data)
    plan.dinners = [
        _from_dict(WeekDinner, d)
        for d in data.get("dinners", [])
        if isinstance(d, dict)
    ]
    return plan


# Cooked recipes remembered, newest last.
MAX_COOKED = 300


def _shopping_item_from_dict(data: dict[str, Any]) -> ShoppingItem:
    item = _from_dict(ShoppingItem, data)
    # Version 0.3 and earlier stored a single recipe_uid.
    if not item.recipe_uids and data.get("recipe_uid"):
        item.recipe_uids = [data["recipe_uid"]]
    return item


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


class FoodPlanningStore:
    """Holds recipes and the shopping list; persists to .storage."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the store."""
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY, private=True
        )
        self.recipes: list[Recipe] = []
        self.categories: list[str] = []
        # Descriptions the user wrote, by category name; the defaults are
        # in DEFAULT_CATEGORY_DESCRIPTIONS.
        self.category_descriptions: dict[str, str] = {}
        # Item text (see name_key) -> product name, e.g. "2 finhackade
        # schalottenlökar" -> "schalottenlök". Filled by the AI once per new
        # text; what to buy is grouped by product name.
        self.names: dict[str, str] = {}
        # The same without amounts, worked out when names has changed.
        self._bare: dict[str, str] = {}
        self._bare_for: tuple[int, int] | None = None
        # Item text (see name_key) -> store section (see SECTIONS).
        self.sections: dict[str, str] = {}
        self.lists: dict[str, list[ShoppingItem]] = {SHOPPING: []}
        # Products the household always has: not bought unless asked for.
        self.staples: list[str] = []
        # "sv" or "en": the defaults and the texts the app writes itself.
        self.language = "sv"
        self.week = WeekPlan()
        # [{"uid": recipe uid, "at": ISO time}], oldest first.
        self.cooked: list[dict[str, str]] = []
        self._listeners: list[Callable[[], None]] = []

    @property
    def shopping(self) -> list[ShoppingItem]:
        """The shopping list."""
        return self.lists[SHOPPING]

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
        store.recipes = [_from_dict(Recipe, r) for r in data.get("recipes", [])]
        store.names = {
            k: v
            for k, v in (data.get("names") or {}).items()
            if isinstance(k, str) and isinstance(v, str)
        }
        store.sections = {
            k: v
            for k, v in (data.get("sections") or {}).items()
            if isinstance(k, str) and v in SECTIONS
        }
        for list_name in LISTS:
            store.lists[list_name] = [
                _shopping_item_from_dict(i) for i in data.get(list_name, [])
            ]
        store.week = _week_from_dict(data.get("week"))
        store.cooked = [
            c
            for c in data.get("cooked") or []
            if isinstance(c, dict) and isinstance(c.get("uid"), str)
        ][-MAX_COOKED:]
        store._link_items_by_name()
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
        await self._store.async_save(
            {
                "recipes": [asdict(r) for r in self.recipes],
                "categories": self.categories,
                "category_descriptions": self.category_descriptions,
                "names": self.names,
                "sections": self.sections,
                "week": asdict(self.week),
                "cooked": self.cooked,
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

    # Product names

    def product_name(self, text: str) -> str | None:
        """The product name for an item's text, if known."""
        if (name := self.names.get(name_key(text))) is not None:
            return name
        # "3 msk olivolja" is what "olivolja" or "2 msk olivolja" is.
        return self._names_without_amount().get(name_key(parse(text).name))

    def product_section(self, text: str) -> str | None:
        """The store section of an item's text, if known."""
        if (section := self.sections.get(name_key(text))) is not None:
            return section
        name = self.product_name(text)
        if not name or name == ALWAYS_AVAILABLE:
            return None
        return next(
            (
                self.sections[k]
                for k, n in self.names.items()
                if n == name and k in self.sections
            ),
            None,
        )

    def _names_without_amount(self) -> dict[str, str]:
        if self._bare_for != (id(self.names), len(self.names)):
            self._bare = {name_key(parse(k).name): n for k, n in self.names.items()}
            self._bare_for = (id(self.names), len(self.names))
        return self._bare

    def carry_name(self, old_text: str, new_text: str) -> None:
        """Give a rewritten item (new amount, merged) its old product name."""
        if (name := self.product_name(old_text)) is not None:
            self.names.setdefault(name_key(new_text), name)
        if (section := self.sections.get(name_key(old_text))) is not None:
            self.sections.setdefault(name_key(new_text), section)

    def prune_names(self) -> None:
        """Forget names of texts no longer on any recipe or list."""
        used = {name_key(t) for r in self.recipes for t in r.ingredients}
        used.update(name_key(i.summary) for items in self.lists.values() for i in items)
        self.names = {k: v for k, v in self.names.items() if k in used}
        self.sections = {k: v for k, v in self.sections.items() if k in used}

    def sort_shopping(self) -> bool:
        """Order the open shopping items by store section, keeping the order
        within a section. Items without a known section go last. Returns True
        if the order changed.
        """
        order = {section: i for i, section in enumerate(SECTIONS)}
        unknown = len(order)
        items = self.shopping
        open_items = [i for i in items if i.status != STATUS_COMPLETED]
        done = [i for i in items if i.status == STATUS_COMPLETED]
        open_items.sort(
            key=lambda i: order.get(self.product_section(i.summary) or "", unknown)
        )
        new = open_items + done
        if [i.uid for i in new] == [i.uid for i in items]:
            return False
        items[:] = new
        return True

    # Recipes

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

    def delete_recipe(self, uid: str) -> Recipe | None:
        """Delete a recipe and return it, or None if it didn't exist."""
        recipe = self.get_recipe(uid)
        if recipe is not None:
            self.recipes.remove(recipe)
            self.week.dinners = [d for d in self.week.dinners if d.recipe_uid != uid]
        return recipe

    def mark_cooked(self, recipe: Recipe) -> None:
        """Remember that a recipe was cooked; tick it off the week's plan."""
        now = dt_util.utcnow().isoformat()
        self.cooked.append({"uid": recipe.uid, "at": now})
        del self.cooked[:-MAX_COOKED]
        for dinner in self.week.dinners:
            if dinner.recipe_uid == recipe.uid and dinner.cooked_at is None:
                dinner.cooked_at = now
                break

    def unmark_cooked(self, recipe: Recipe) -> bool:
        """Undo the last time a recipe was marked as cooked."""
        last = next((c for c in reversed(self.cooked) if c["uid"] == recipe.uid), None)
        if last is None:
            return False
        self.cooked.remove(last)
        for dinner in self.week.dinners:
            if dinner.recipe_uid == recipe.uid and dinner.cooked_at == last["at"]:
                dinner.cooked_at = None
        return True

    def last_cooked(self, uid: str) -> str | None:
        """When a recipe was last cooked (ISO time), if ever."""
        return next((c["at"] for c in reversed(self.cooked) if c["uid"] == uid), None)

    # Shopping list

    def product_key(self, text: str) -> str:
        """The product name of an item's text, or the text if it has none yet."""
        return self.product_name(text) or name_key(text)

    def is_staple(self, text: str) -> bool:
        """Something the household always has, or that needn't be bought."""
        key = self.product_key(text)
        # Also by text: it may have been marked before it got its name.
        return (
            key == ALWAYS_AVAILABLE
            or key in self.staples
            or name_key(text) in self.staples
        )

    def set_staple(self, product: str, staple: bool) -> None:
        """Remember (or forget) that the household always has a product."""
        if not staple:
            self.staples = [s for s in self.staples if s != product]
        elif product and product != ALWAYS_AVAILABLE and product not in self.staples:
            self.staples.append(product)

    def get_item(self, list_name: str, uid: str) -> ShoppingItem | None:
        """Return the item with this uid from a list."""
        return next((i for i in self.lists[list_name] if i.uid == uid), None)

    def open_items(self, list_name: str) -> list[ShoppingItem]:
        """Return a list's items that haven't been ticked off."""
        return [i for i in self.lists[list_name] if i.status == STATUS_NEEDS_ACTION]

    def delete_items(self, list_name: str, uids: set[str]) -> None:
        """Delete items from a list."""
        self.lists[list_name][:] = [
            i for i in self.lists[list_name] if i.uid not in uids
        ]

    def move_item(self, list_name: str, uid: str, previous_uid: str | None) -> bool:
        """Move an item to just after previous_uid, or first if None.

        Returns False if the item does not exist.
        """
        items = self.lists[list_name]
        item = self.get_item(list_name, uid)
        if item is None:
            return False
        items.remove(item)
        index = next(
            (i + 1 for i, other in enumerate(items) if other.uid == previous_uid),
            0 if previous_uid is None else len(items),
        )
        items.insert(index, item)
        return True

    def add_recipe_to_shopping(
        self,
        recipe: Recipe,
        *,
        ingredients: list[str] | None = None,
        merge: bool = True,
    ) -> list[ShoppingItem]:
        """Add a recipe's ingredients. What's already on the list for the recipe
        is skipped; the same product for something else is added up.

        Without a choice of ingredients, staples are left out. Returns the
        items added or changed.
        """
        if ingredients is not None:
            # A chosen subset; only the recipe's own ingredients count.
            own = set(recipe.ingredients)
            ingredients = [i for i in ingredients if i in own]
        else:
            ingredients = [i for i in recipe.ingredients if not self.is_staple(i)]
        have = [
            name_key(text)
            for item in self.open_items(SHOPPING)
            for text in item.sources.get(recipe.uid, [])
        ]
        # Items from before sources existed only know which recipe they're for.
        have += [
            name_key(item.summary)
            for item in self.open_items(SHOPPING)
            if recipe.uid in item.recipe_uids and not item.sources
        ]
        changed: list[ShoppingItem] = []
        for text in ingredients:
            if name_key(text) in have:
                have.remove(name_key(text))
                continue
            item = ShoppingItem(
                text,
                description=recipe.title,
                recipe_uids=[recipe.uid],
                sources={recipe.uid: [text]},
            )
            self.shopping.append(item)
            result = (merge and self._merge_into_existing(item)) or item
            if all(result is not c for c in changed):
                changed.append(result)
        return changed

    # Merging

    def _same_thing(self, a: ShoppingItem, b: ShoppingItem) -> bool:
        name_a, name_b = self.product_name(a.summary), self.product_name(b.summary)
        if name_a and name_b and name_a != name_b:
            return False
        return same_product(parse(a.summary).name, parse(b.summary).name)

    def _merge_into_existing(self, item: ShoppingItem) -> ShoppingItem | None:
        """Add an item to an earlier open one for the same thing, if any."""
        for other in self.open_items(SHOPPING):
            if other is item:
                break  # into earlier ones, so their order and wording stay
            if not self._same_thing(other, item):
                continue
            text = total([other.summary, item.summary])
            self.carry_name(other.summary, text)
            self.carry_name(item.summary, text)
            other.summary = text
            names = (other.description or "").split(RECIPE_SEPARATOR)
            names += (item.description or "").split(RECIPE_SEPARATOR)
            other.description = (
                RECIPE_SEPARATOR.join(dict.fromkeys(n for n in names if n)) or None
            )
            other.recipe_uids = list(
                dict.fromkeys(other.recipe_uids + item.recipe_uids)
            )
            for uid, texts in item.sources.items():
                other.sources.setdefault(uid, []).extend(texts)
            self.delete_items(SHOPPING, {item.uid})
            return other
        return None

    def merge_duplicates(self) -> bool:
        """Add up open items that are the same thing. True if any were."""
        merged = False
        for item in self.open_items(SHOPPING):
            if any(i is item for i in self.shopping):
                merged |= self._merge_into_existing(item) is not None
        return merged

    def relevant_names(self, texts: list[str], limit: int) -> list[str]:
        """Product names to show the AI: those resembling the texts first."""
        names = sorted({n for n in self.names.values() if n != ALWAYS_AVAILABLE})
        text = " ".join(" ".join(product_words(t)) for t in texts)
        words = text.split()

        def resembles(name: str) -> bool:
            return name in text or any(
                word[:4] == part[:4] for word in words for part in name.split()
            )

        return sorted(names, key=lambda n: not resembles(n))[:limit]

    def recipe_open_items(self, recipe: Recipe) -> int:
        """How many open shopping items are for a recipe."""
        return sum(recipe.uid in i.recipe_uids for i in self.open_items(SHOPPING))
