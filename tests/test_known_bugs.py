"""Known bugs, written as the behavior we want.

Each is expected to fail. Fixing a bug makes its test pass, which fails the
run until the marker is removed.
"""

from __future__ import annotations

import asyncio
import contextlib
import json

from fp import extraction, merge, pantry_match, weekly
from fp.offers import matching
from fp.store import Recipe, ShoppingItem, WeekDinner, WeekPlan
import pytest


def bug(reason):
    # Only a failed assertion counts, so a broken test can't pose as the bug.
    return pytest.mark.xfail(reason=reason, raises=AssertionError)


@bug("the second recipe's amount is dropped")
def test_same_ingredient_in_two_recipes_is_added_up(store):
    for title in ("A", "B"):
        store.add_recipe_to_shopping(Recipe(title, ["500 g köttfärs"]))
    summaries = [i.summary for i in store.shopping]
    assert summaries in (["1000 g köttfärs"], ["1 kg köttfärs"], ["500 g köttfärs"] * 2)


@bug("a merged item isn't recognized, so it's added again")
def test_shopping_twice_adds_nothing_the_second_time(store):
    recipe = Recipe("A", ["2 msk olivolja"])
    store.add_recipe_to_shopping(recipe)
    store.shopping[0].summary = "3 msk olivolja"  # as the AI merge rewrites it
    store.add_recipe_to_shopping(recipe)
    assert len(store.shopping) == 1


@bug("a new empty week replaces last week's plan")
def test_adding_early_monday_keeps_pinned_dinners(store, planner, clock):
    pinned, new = store.recipes = [Recipe("Pinned"), Recipe("New")]
    store.week = WeekPlan("2026-W47", dinners=[WeekDinner(pinned.uid, pinned=True)])
    clock(2026, 11, 23, 6)
    planner.add(new)
    assert pinned.uid in [d.recipe_uid for d in store.week.dinners]


@bug("the week already exists, so planning is skipped")
def test_adding_early_monday_does_not_cancel_the_plan(store, planner, entry, clock):
    recipe = Recipe("New")
    store.recipes = [recipe]
    clock(2026, 11, 23, 6)
    planner.add(recipe)
    clock(2026, 11, 23, 7)
    planner._run_new_week()
    assert len(entry.tasks) == 1


@bug("the plan made on Sunday belongs to the week that ends that day")
def test_sunday_plan_is_there_on_monday(store, planner, clock):
    store.recipes = [Recipe("A")]
    clock(2026, 11, 22, 7)
    asyncio.run(planner.async_plan(new_week=True))
    clock(2026, 11, 23, 8)
    assert planner.current() is not None


@bug("picks don't look at what was added meanwhile")
def test_adding_while_the_ai_plans_gives_no_duplicate(hass, store, planner):
    store.recipes = [Recipe(f"R{i}") for i in range(8)]
    original = hass.services.async_call

    async def slow_call(*args, **kwargs):
        planner.add(planner.candidates(set())[0].recipe)
        return await original(*args, **kwargs)

    hass.services.async_call = slow_call
    hass.services.answers = [{"picks": [f"{n} | x" for n in range(1, 6)]}]
    plan = asyncio.run(planner.async_plan())
    uids = [d.recipe_uid for d in plan.dinners]
    assert len(uids) == len(set(uids))


@bug("the old plan is replaced before the AI has answered")
def test_unexpected_ai_error_keeps_the_plan(hass, store, planner):
    store.recipes = [Recipe(f"R{i}") for i in range(8)]
    store.week = WeekPlan(
        weekly.week_id(), dinners=[WeekDinner(r.uid) for r in store.recipes[:5]]
    )
    hass.services.answers = [ValueError("unexpected")]
    with contextlib.suppress(ValueError):
        asyncio.run(planner.async_plan())
    assert len(store.week.dinners) == 5


@bug("a cooked dinner still counts as being in the plan")
def test_cooked_dinner_can_be_added_again(store, planner):
    recipe = Recipe("A")
    store.recipes = [recipe]
    store.week = WeekPlan(
        weekly.week_id(), dinners=[WeekDinner(recipe.uid, cooked_at="x")]
    )
    planner.add(recipe)
    assert len(planner.open_dinners()) == 1


@bug("parse_names lowercases everything")
def test_reason_keeps_its_casing(hass, store, planner):
    store.recipes = [Recipe(f"R{i}") for i in range(8)]
    hass.services.answers = [{"picks": ["1 | lax −20 % på Willys"]}]
    plan = asyncio.run(planner.async_plan())
    assert plan.dinners[0].reason == "Lax −20 % på Willys"


@bug("Vegetariskt counts as a dinner category")
def test_vegetarian_cake_is_not_dinner(store):
    cake = Recipe("Kladdkaka", categories=["Bakning", "Vegetariskt"])
    assert not weekly.is_dinner(store, cake)


@bug("dinner categories are a fixed list of names")
def test_renamed_dinner_category_is_still_dinner(store):
    store.categories = ["Huvudrätter", "Sallad"]
    assert weekly.is_dinner(store, Recipe("Gryta", categories=["Huvudrätter"]))


@bug("the raw text is stored as the product name for good")
def test_item_the_ai_skipped_is_asked_about_again(hass, store, entry):
    store.lists["shopping"] = [ShoppingItem("2 vitlöksklyftor")]
    hass.services.answers = [{"names": []}]
    asyncio.run(pantry_match.async_name_items(hass, entry, ["2 vitlöksklyftor"]))
    assert pantry_match.unnamed_texts(store) == ["2 vitlöksklyftor"]


@bug("known names are cut off alphabetically at 400")
def test_relevant_known_name_is_shown_to_the_ai(hass, store, entry):
    store.names = {f"k{i}": f"a{i:03}" for i in range(400)} | {"1 vitlök": "vitlök"}
    asyncio.run(pantry_match.async_name_items(hass, entry, ["2 vitlöksklyftor"]))
    prompt = hass.services.calls[0]["instructions"]
    known = next(x for x in prompt.splitlines() if x.startswith("Known names:"))
    assert "vitlök" in known


@bug("nothing is saved until every batch has been answered")
def test_finished_batch_is_saved_when_a_later_one_fails(
    hass, store, entry, monkeypatch
):
    monkeypatch.setattr(pantry_match, "async_call_later", lambda *_a: lambda: None)
    texts = [f"vara {i}" for i in range(pantry_match.BATCH_SIZE * 2)]
    store.lists["shopping"] = [ShoppingItem(t) for t in texts]
    answer = [f"{n} | namn {n} | dairy" for n in range(1, pantry_match.BATCH_SIZE + 1)]
    hass.services.answers = [{"names": answer}, extraction.HomeAssistantError("down")]
    asyncio.run(pantry_match.PantryMatcher(hass, entry)._async_run())
    assert len(hass.services.calls) == 2
    saved = (store._store.data or {}).get("names", {})
    assert len(saved) == pantry_match.BATCH_SIZE


@bug("a time with a unit isn't understood")
def test_time_with_unit():
    assert extraction.as_minutes("30 min") == 30


@bug("the merge asks the AI even when every product is known and different")
def test_no_ai_call_for_known_different_products(hass, store, entry):
    items = [ShoppingItem(t) for t in ("mjölk", "bröd", "tvål")]
    store.lists["shopping"] = items
    store.names = {i.summary: i.summary for i in items}
    asyncio.run(merge.async_merge_list(hass, entry, "shopping", {items[2].uid}))
    assert not hass.services.calls


@bug("the whole structured data is sent, reviews included")
def test_reviews_are_not_sent_to_the_ai():
    recipe = {
        "@type": "Recipe",
        "name": "Soppa",
        "review": [{"reviewBody": "Jättegott"}],
    }
    page = f'<script type="application/ld+json">{json.dumps(recipe)}</script>'
    text = extraction._parse_page(page, "https://example.com").text
    assert "reviewBody" not in text


@bug("stemming differs between singular and plural, and traps hide the product")
@pytest.mark.parametrize(
    ("product", "heading"),
    [
        ("banan", "BANANER"),
        ("citron", "CITRONER"),
        ("champinjon", "CHAMPINJONER"),
        ("kokosmjölk", "KOKOSMJÖLK"),
        ("sötpotatis", "SÖTPOTATIS"),
        ("ost", "HUSHÅLLSOST"),
        ("lax", "LAXFILÉ"),
    ],
)
def test_offer_matches(product, heading):
    assert matching.match_products(heading, {product}) == [product]


@bug("every product is parsed again for every offer")
def test_product_words_are_worked_out_once(monkeypatch):
    calls = []
    original = matching.words
    monkeypatch.setattr(matching, "words", lambda t: calls.append(t) or original(t))
    for heading in ("MJÖLK", "SMÖR", "BRÖD"):
        matching.match_products(heading, {"kaffe"})
    assert calls.count("kaffe") == 1
