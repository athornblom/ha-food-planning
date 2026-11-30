"""What works today and must keep working through the rebuild."""

from __future__ import annotations

import asyncio

from fp import ai_usage, extraction, merge, products, store as store_module
from fp.offers import matching, models
from fp.store import Recipe, ShoppingItem
import pytest


def load():
    return asyncio.run(store_module.FoodPlanningStore.async_create(None))


def test_stored_data_loads(store):
    loaded = load()
    assert [r.title for r in loaded.recipes] == ["Köttfärssås", "Kladdkaka"]
    assert loaded.shopping[1].recipe_uids == ["r1"]
    assert loaded.week.dinners[0].pinned
    assert "x" not in loaded.sections
    assert loaded.last_cooked("r1") == "2026-11-10T17:00:00+00:00"


def test_stored_data_survives_saving(store):
    loaded = load()
    asyncio.run(loaded.async_save())
    saved = loaded._store.data
    assert [r["uid"] for r in saved["recipes"]] == ["r1", "r2"]
    assert [i["summary"] for i in saved["shopping"]] == ["Mjölk", "500 g köttfärs"]
    assert saved["category_descriptions"] == {"Bakning": "Allt i ugn."}
    assert saved["week"]["dinners"][0]["recipe_uid"] == "r1"


def test_shopping_is_sorted_by_section(store):
    store.sections = {"mjölk": "dairy", "lök": "fruit_veg"}
    store.lists["shopping"] = [ShoppingItem(s) for s in ("okänd", "Mjölk", "Lök")]
    assert store.sort_shopping()
    assert [i.summary for i in store.shopping] == ["Lök", "Mjölk", "okänd"]
    assert not store.sort_shopping()


@pytest.mark.parametrize(
    "url",
    [
        "http://www.example.com/a/?utm_source=x",
        "https://example.com/a#top",
        "https://example.com/a?fbclid=1",
    ],
)
def test_same_page_is_recognized(url):
    assert store_module.url_key(url) == store_module.url_key("https://example.com/a")


def test_renamed_category_keeps_its_recipes(store):
    recipe = Recipe("A", categories=["Middag"])
    store.recipes = [recipe]
    store.set_categories(["Huvudrätt"], {"Middag": "Huvudrätt"})
    assert recipe.categories == ["Huvudrätt"]


def test_merge_leaves_items_changed_meanwhile(store):
    store.lists["shopping"] = [
        ShoppingItem("1 lök", uid="a"),
        ShoppingItem("2 lök", uid="b"),
    ]
    snapshot = {"i1": ("a", "1 lök"), "i2": ("b", "2 lök")}
    store.shopping[1].summary = "5 lök"
    groups = merge.parse_groups(["i1, i2 | 3 lök"])
    assert merge.apply_groups(store, "shopping", snapshot, groups) == 0
    assert [i.summary for i in store.shopping] == ["1 lök", "5 lök"]


def test_product_names_are_parsed():
    lines = [
        "1 | Schalottenlök | fruit_veg",
        "2 | - | spices",
        "3 | sak | nowhere",
        "junk",
    ]
    assert products.parse_named(lines) == {
        0: ("schalottenlök", "fruit_veg"),
        1: ("-", "spices"),
        2: ("sak", "other"),
    }


def test_recipe_is_found_in_structured_data():
    page = '<script type="application/ld+json">{"@graph":[{"@type":"Recipe","name":"Soppa","image":"/a.jpg"}]}</script>'
    source = extraction._parse_page(page, "https://example.com/x")
    assert "Soppa" in source.text
    assert source.image_url == "https://example.com/a.jpg"


def test_offer_discount_is_only_what_the_flyer_states():
    raw = {
        "id": "1",
        "heading": "Kaffe",
        "pricing": {"price": 40},
        "description": "SPARA 10:00",
    }
    offer = models.parse_offer(raw, "s")
    assert (offer.ordinary_price, offer.discount_percent) == (50, 20)
    raw["description"] = ""
    assert models.parse_offer(raw, "s").discount_percent is None


@pytest.mark.parametrize(
    ("product", "heading", "expected"),
    [
        ("tomat", "TOMATER", True),
        ("grädde", "EKOLOGISK VISPGRÄDDE", True),
        ("smör", "SMÖRGÅSMAT", False),
        ("mjölk", "KOKOSMJÖLK", False),
    ],
)
def test_offer_matching(product, heading, expected):
    assert bool(matching.match_products(heading, {product})) is expected


def test_plan_falls_back_to_scores_when_ai_fails(hass, store, planner):
    store.recipes = [Recipe(f"R{i}", ["x"]) for i in range(8)]
    hass.services.answers = [extraction.HomeAssistantError("down")]
    plan = asyncio.run(planner.async_plan())
    assert len(plan.dinners) == 5


def test_ai_calls_are_counted(hass):
    async def call():
        return await extraction.async_generate_data(
            hass, task_name="t", instructions="12345", structure={}, ai_task_entity=None
        )

    hass.services.answers = [{"a": 1}, ValueError("x"), "not a dict"]
    assert asyncio.run(call()) == {"a": 1}
    with pytest.raises(ValueError):
        asyncio.run(call())
    with pytest.raises(extraction.HomeAssistantError):
        asyncio.run(call())
    assert ai_usage.get_usage(hass.data).as_dict() == {
        "t": {"calls": 3, "failures": 2, "prompt_chars": 15}
    }


def test_pantry_is_backed_up_before_it_is_dropped(store, monkeypatch):
    saved = {}

    class Storage(type(store._store)):
        def __init__(self, _hass, _version, key, **_kwargs):
            super().__init__()
            self.key = key

        async def async_load(self):
            return (
                saved.get(self.key)
                if "backup" in self.key
                else await super().async_load()
            )

        async def async_save(self, data):
            saved[self.key] = data

    monkeypatch.setattr(store_module, "Store", Storage)
    loaded = load()
    load()
    snapshots = saved[store_module.PANTRY_BACKUP_KEY]["snapshots"]
    assert [s["items"] for s in snapshots] == [[{"summary": "Ris", "uid": "p1"}]]
    asyncio.run(loaded.async_save())
    assert "pantry" not in saved["food_planning"]


def test_staples_are_left_out_unless_chosen(store):
    store.names = {"2 msk olja": "olja", "salt": "-", "1 lök": "lök"}
    store.set_staple("olja", True)
    recipe = Recipe("A", ["2 msk olja", "salt", "1 lök"])
    added = store.add_recipe_to_shopping(recipe)
    assert [i.summary for i in added] == ["1 lök"]
    added = store.add_recipe_to_shopping(recipe, ingredients=["2 msk olja"])
    assert [i.summary for i in added] == ["2 msk olja"]


def test_staple_marked_before_it_had_a_name(store):
    store.set_staple("2 msk olja", True)
    store.names = {"2 msk olja": "olja"}
    assert store.is_staple("2 msk olja")


def test_cooked_can_be_undone(store):
    recipe = Recipe("A")
    store.recipes = [recipe]
    store.week.dinners = [store_module.WeekDinner(recipe.uid)]
    store.mark_cooked(recipe)
    assert store.week.dinners[0].cooked_at
    assert store.unmark_cooked(recipe)
    assert not store.cooked
    assert store.week.dinners[0].cooked_at is None
    assert not store.unmark_cooked(recipe)


def test_only_chosen_dinners_roll_over(hass, store, planner):
    store.recipes = [Recipe("Pinned"), Recipe("Left over")]
    store.week = store_module.WeekPlan(
        "2026-W47",
        dinners=[
            store_module.WeekDinner(store.recipes[0].uid, pinned=True),
            store_module.WeekDinner(store.recipes[1].uid, rolled_over=True),
        ],
    )
    plan = asyncio.run(planner.async_plan(count=1))
    assert [planner.title(d) for d in plan.dinners] == ["Pinned"]
