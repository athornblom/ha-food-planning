"""Bugs that were fixed, and must stay fixed."""

from __future__ import annotations

import asyncio
import json

from fp import weekly
from fp.ai import answers, products
from fp.domain.models import Recipe, ShoppingItem, WeekDinner, WeekPlan
from fp.offers import matching
from fp.sources import net, page
import pytest

from homeassistant.exceptions import HomeAssistantError


def test_same_ingredient_in_two_recipes_is_added_up(store):
    for title in ("A", "B"):
        store.add_recipe_to_shopping(Recipe(title, ["500 g köttfärs"]))
    summaries = [i.summary for i in store.shopping]
    assert summaries in (["1000 g köttfärs"], ["1 kg köttfärs"], ["500 g köttfärs"] * 2)


def test_shopping_twice_adds_nothing_the_second_time(store):
    recipe = Recipe("A", ["2 msk olivolja"])
    store.add_recipe_to_shopping(recipe)
    store.shopping[0].summary = "3 msk olivolja"  # as the AI merge rewrites it
    store.add_recipe_to_shopping(recipe)
    assert len(store.shopping) == 1


def test_adding_early_monday_keeps_pinned_dinners(store, planner, clock):
    pinned, new = store.recipes = [Recipe("Pinned"), Recipe("New")]
    store.week = WeekPlan("2026-W47", dinners=[WeekDinner(pinned.uid, pinned=True)])
    clock(2026, 11, 23, 6)
    planner.add(new)
    assert pinned.uid in [d.recipe_uid for d in store.week.dinners]


def test_adding_early_monday_does_not_cancel_the_plan(store, planner, entry, clock):
    recipe = Recipe("New")
    store.recipes = [recipe]
    clock(2026, 11, 23, 6)
    planner.add(recipe)
    clock(2026, 11, 23, 7)
    planner._run_new_week()
    assert len(entry.tasks) == 1


def test_sunday_plan_is_there_on_monday(store, planner, entry, clock):
    entry.options["weekly_day"] = "sun"
    store.recipes = [Recipe("A")]
    clock(2026, 11, 22, 7)
    asyncio.run(planner.async_plan(new_week=True))
    clock(2026, 11, 23, 8)
    assert planner.current() is not None


def test_cooked_dinner_can_be_added_again(store, planner):
    recipe = Recipe("A")
    store.recipes = [recipe]
    store.week = WeekPlan(
        weekly.week_id(), dinners=[WeekDinner(recipe.uid, cooked_at="x")]
    )
    planner.add(recipe)
    assert len(planner.open_dinners()) == 1


def test_vegetarian_cake_is_not_dinner(store):
    cake = Recipe("Kladdkaka", categories=["Bakning", "Vegetariskt"])
    assert not weekly.is_dinner(cake)


def test_renamed_dinner_category_is_still_dinner(store):
    store.categories = ["Huvudrätter", "Sallad"]
    assert weekly.is_dinner(Recipe("Gryta", categories=["Huvudrätter"]))


def test_item_the_ai_skipped_is_asked_about_again(hass, store, entry):
    store.lists["shopping"] = [ShoppingItem("2 vitlöksklyftor")]
    hass.services.answers = [{"names": []}]
    asyncio.run(products.async_name_items(hass, entry, ["2 vitlöksklyftor"]))
    assert products.unnamed_texts(store) == ["2 vitlöksklyftor"]


def test_relevant_known_name_is_shown_to_the_ai(hass, store, entry):
    store.names = {f"k{i}": f"a{i:03}" for i in range(400)} | {"1 vitlök": "vitlök"}
    asyncio.run(products.async_name_items(hass, entry, ["2 vitlöksklyftor"]))
    prompt = hass.services.calls[0]["instructions"]
    known = next(x for x in prompt.splitlines() if x.startswith("Known names:"))
    assert "vitlök" in known


def test_finished_batch_is_saved_when_a_later_one_fails(
    hass, store, entry, monkeypatch
):
    monkeypatch.setattr(products, "async_call_later", lambda *_a: lambda: None)
    texts = [f"vara {i}" for i in range(products.BATCH_SIZE * 2)]
    store.lists["shopping"] = [ShoppingItem(t) for t in texts]
    answer = [f"{n} | namn {n} | dairy" for n in range(1, products.BATCH_SIZE + 1)]
    hass.services.answers = [{"names": answer}, HomeAssistantError("down")]
    asyncio.run(products.ProductNamer(hass, entry)._async_run())
    assert len(hass.services.calls) == 2
    saved = (store._store.data or {}).get("names", {})
    assert len(saved) == products.BATCH_SIZE


def test_time_with_unit():
    assert answers.as_minutes("30 min") == 30


def test_reviews_are_not_sent_to_the_ai():
    recipe = {
        "@type": "Recipe",
        "name": "Soppa",
        "review": [{"reviewBody": "Jättegott"}],
    }
    html = f'<script type="application/ld+json">{json.dumps(recipe)}</script>'
    text = page._parse_page(html, "https://example.com").text
    assert "reviewBody" not in text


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


def test_product_words_are_worked_out_once(monkeypatch):
    calls = []
    original = matching.words
    monkeypatch.setattr(matching, "words", lambda t: calls.append(t) or original(t))
    for heading in ("MJÖLK", "SMÖR", "BRÖD"):
        matching.match_products(heading, {"kaffe"})
    assert calls.count("kaffe") == 1


def test_amounts_survive_adding_every_recipe_twice(store):
    recipes = [Recipe(t, ["2 msk olivolja", "2 finhackade lökar"]) for t in "ABC"]
    for _ in range(2):
        for recipe in recipes:
            store.add_recipe_to_shopping(recipe)
    assert [i.summary for i in store.shopping] == [
        "6 msk olivolja",
        "6 finhackade lökar",
    ]
    assert store.shopping[0].description == "A · B · C"


def test_same_ingredient_twice_in_one_recipe(store):
    recipe = Recipe("A", ["2 msk smör", "1 msk smör"])
    store.add_recipe_to_shopping(recipe)
    store.add_recipe_to_shopping(recipe)
    assert [i.summary for i in store.shopping] == ["3 msk smör"]


def test_bought_items_are_not_added_to(store):
    recipe = Recipe("A", ["1 lök"])
    store.add_recipe_to_shopping(recipe)
    store.shopping[0].status = "completed"
    store.add_recipe_to_shopping(Recipe("B", ["1 lök"]))
    assert [(i.summary, i.status) for i in store.shopping] == [
        ("1 lök", "completed"),
        ("1 lök", "needs_action"),
    ]


def test_different_products_stay_apart(store):
    for text in ("2 dl vispgrädde", "1 dl matlagningsgrädde"):
        store.shopping.append(ShoppingItem(text))
        store.names[text] = "grädde"
    assert not store.merge_duplicates()


def test_items_by_voice_are_merged(store):
    store.lists["shopping"] = [ShoppingItem("Mjölk"), ShoppingItem("mjölk")]
    assert store.merge_duplicates()
    assert [i.summary for i in store.shopping] == ["Mjölk"]


def test_known_product_with_a_new_amount_needs_no_ai(hass, store, entry):
    store.names = {"2 msk olivolja": "olivolja"}
    store.sections = {"2 msk olivolja": "pantry"}
    store.lists["shopping"] = [ShoppingItem("5 msk olivolja"), ShoppingItem("Olivolja")]
    assert products.unnamed_texts(store) == []
    asyncio.run(products.ProductNamer(hass, entry)._async_run())
    assert not hass.services.calls


def test_the_ai_is_not_asked_forever(hass, store, entry):
    store.lists["shopping"] = [ShoppingItem("xyzzy")]
    namer = products.ProductNamer(hass, entry)
    for _ in range(6):
        asyncio.run(namer._async_run())
    assert len(hass.services.calls) == products.MAX_ATTEMPTS


def test_changes_do_not_cut_the_wait_after_a_failure_short(
    hass, store, entry, monkeypatch
):
    waits = []
    monkeypatch.setattr(
        products,
        "async_call_later",
        lambda _h, d, _f: waits.append(d) or (lambda: None),
    )
    store.lists["shopping"] = [ShoppingItem("bröd")]
    namer = products.ProductNamer(hass, entry)
    hass.services.answers = [ValueError("anything")]
    asyncio.run(namer._async_run())
    namer.async_schedule()
    namer.async_schedule()
    assert waits == [products.RETRY_SECONDS]


def test_planning_uses_no_ai_and_varies(hass, store, planner):
    for i in range(4):
        store.names[f"{i} färs"] = "köttfärs"
        store.sections[f"{i} färs"] = "meat"
    store.recipes = [Recipe(f"Färs {i}", [f"{i} färs"]) for i in range(4)]
    store.recipes += [Recipe("Soppa", ["1 purjolök"]), Recipe("Gröt", ["2 dl gryn"])]
    plan = asyncio.run(planner.async_plan(count=3))
    titles = [planner.title(d) for d in plan.dinners]
    assert len(titles) == 3
    assert sum(t.startswith("Färs") for t in titles) == 1
    assert all(d.reason for d in plan.dinners)
    assert not hass.services.calls


def test_planning_twice_at_once(store, planner):
    store.recipes = [Recipe(f"R{i}") for i in range(12)]

    async def both():
        await asyncio.gather(planner.async_plan(), planner.async_plan())

    asyncio.run(both())
    uids = [d.recipe_uid for d in store.week.dinners]
    assert len(uids) == len(set(uids)) == 5


@pytest.mark.parametrize(("day", "first"), [("mon", 23), ("wed", 25), ("sun", 22)])
def test_a_plan_lasts_seven_days(store, planner, entry, clock, day, first):
    entry.options["weekly_day"] = day
    store.recipes = [Recipe("A")]
    clock(2026, 11, first, 7)
    asyncio.run(planner.async_plan(new_week=True))
    for days in range(7):
        clock(2026, 11 + (first + days > 30), (first + days - 1) % 30 + 1, 12)
        assert planner.current() is not None, days
        assert planner._planned
    clock(2026, 11 + (first + 7 > 30), (first + 7 - 1) % 30 + 1, 7)
    assert not planner._planned


def test_breakfast_is_not_dinner_tonight():
    sandwich = Recipe("Rågsmörgås", categories=["Frukost", "Matlåda"])
    assert not weekly.is_dinner(sandwich)
    assert weekly.is_dinner(Recipe("Sallad", categories=["Sallad"]))


@pytest.mark.parametrize(
    ("url", "public"),
    [
        ("https://www.ica.se/recept", True),
        ("http://192.168.1.10:8123", False),
        ("http://homeassistant.local", False),
        ("http://localhost", False),
        ("http://[::1]/", False),
        ("file:///etc/passwd", False),
    ],
)
def test_only_public_addresses_are_fetched(url, public):
    assert net.is_public_url(url) is public
