"""Plays whole weeks: plan, shop, change your mind, shop again, cook."""

from __future__ import annotations

import asyncio
import random

from fp.domain.models import Recipe, ShoppingItem
from fp.domain.quantities import parse
import pytest


def names(store, *pairs):
    for text, name in pairs:
        store.names[text.casefold()] = name


def listed(store, status="needs_action"):
    return [i.summary for i in store.shopping if i.status == status]


def buy_all(store):
    for item in store.shopping:
        item.status = "completed"


@pytest.fixture
def week(store, planner):
    """Adds recipes to the store and the week."""

    def add(title, *ingredients):
        recipe = Recipe(title, list(ingredients))
        store.recipes.append(recipe)
        planner.add(recipe)
        return recipe

    return add


def ticked(planner):
    return [
        r["key"]
        for r in planner.shopping_rows()
        if not r["staple"] and not r["on_list"]
    ]


def test_different_kinds_of_a_product_are_both_bought(store, planner, week):
    names(store, ("2 dl vispgrädde", "grädde"), ("1 dl matlagningsgrädde", "grädde"))
    week("A", "2 dl vispgrädde")
    planner.add_to_shopping(ticked(planner))
    week("B", "1 dl matlagningsgrädde")
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["2 dl vispgrädde", "1 dl matlagningsgrädde"]


def test_a_dinner_added_later_is_shopped_for_too(store, planner, week):
    names(store, ("500 g färs", "färs"), ("300 g färs", "färs"))
    week("A", "500 g färs")
    planner.add_to_shopping(ticked(planner))
    week("B", "300 g färs")
    assert planner.to_buy() == ["300 g färs"]
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["800 g färs"]
    assert planner.to_buy() == []


@pytest.mark.parametrize("clear", [False, True])
def test_bought_food_is_not_bought_again(store, planner, week, clear):
    week("A", "500 g färs", "1 lök")
    planner.add_to_shopping(ticked(planner))
    buy_all(store)
    if clear:
        store.shopping.clear()
    assert planner.to_buy() == []
    planner.add_to_shopping(ticked(planner))
    planner.add_to_shopping()
    assert listed(store) == []


def test_what_you_have_is_not_asked_about_again(store, planner, week):
    week("A", "500 g färs", "1 lök")
    planner.add_to_shopping(["500 g färs"])
    assert listed(store) == ["500 g färs"]
    assert ticked(planner) == []
    # Ticking it after all buys it, once.
    planner.add_to_shopping(["1 lök"])
    planner.add_to_shopping(["1 lök"])
    assert listed(store) == ["500 g färs", "1 lök"]


def test_removing_a_dinner_takes_its_food_off(store, planner, week):
    week("A", "500 g färs", "1 lök")
    b = week("B", "300 g färs", "2 dl ris")
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["800 g färs", "1 lök", "2 dl ris"]
    planner.remove(b.uid)
    assert listed(store) == ["500 g färs", "1 lök"]
    assert store.shopping[0].description == "A"
    planner.add(b)
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["800 g färs", "1 lök", "2 dl ris"]


def test_removing_a_dinner_leaves_what_is_yours(store, planner, week):
    store.shopping.append(ShoppingItem("200 g färs"))
    a = week("A", "500 g färs", "1 lök", "2 dl ris")
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["700 g färs", "1 lök", "2 dl ris"]
    store.shopping[1].summary = "5 lök"  # changed by hand
    store.shopping[2].status = "completed"  # bought
    planner.remove(a.uid)
    assert [i.summary for i in store.shopping] == ["200 g färs", "5 lök", "2 dl ris"]


def test_food_added_from_the_recipe_itself_stays(store, planner, week):
    a = week("A", "500 g färs")
    store.add_recipe_to_shopping(a)
    assert planner.to_buy() == []
    planner.remove(a.uid)
    assert listed(store) == ["500 g färs"]


def test_something_on_the_list_by_hand_is_enough(store, planner, week):
    store.shopping.append(ShoppingItem("Mjölk"))
    week("A", "2 dl mjölk")
    assert planner.to_buy() == []
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["Mjölk"]


def test_the_same_ingredient_twice_in_a_recipe(store, planner, week):
    week("A", "1 msk smör", "1 msk smör")
    planner.add_to_shopping(ticked(planner))
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["2 msk smör"]


def test_a_new_plan_keeps_what_was_shopped_for(store, planner):
    store.recipes = [
        Recipe(f"R{i}", [f"{i + 1} dl vara{chr(97 + i)}"]) for i in range(9)
    ]
    plan = asyncio.run(planner.async_plan(count=3))
    before = [d.recipe_uid for d in plan.dinners]
    planner.add_to_shopping(ticked(planner))
    plan = asyncio.run(planner.async_plan(count=3))
    assert [d.recipe_uid for d in plan.dinners] == before


def test_next_week_drops_unbought_food_of_dropped_dinners(store, planner, clock):
    a, _ = store.recipes = [Recipe("A", ["500 g färs"]), Recipe("B", ["300 g färs"])]
    clock(2026, 11, 24, 12)
    asyncio.run(planner.async_plan(count=2))
    planner.pin(a.uid, True)
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["800 g färs"]
    clock(2026, 12, 1, 12)
    planner._ensure_week()
    assert [planner.title(d) for d in store.week.dinners] == ["A"]
    assert listed(store) == ["500 g färs"]
    assert planner.to_buy() == []


def test_deleting_a_recipe_takes_its_food_off(store, planner, week):
    a = week("A", "500 g färs")
    planner.add_to_shopping(ticked(planner))
    store.delete_recipe(a.uid)
    assert listed(store) == []


def test_cooking_twice_a_day_counts_once(store, planner, week, clock):
    a = week("A", "1 lök")
    assert store.mark_cooked(a)
    assert not store.mark_cooked(a)
    assert len(store.cooked) == 1
    assert store.unmark_cooked(a)
    assert store.cooked == []
    assert len(planner.open_dinners()) == 1
    store.mark_cooked(a)
    clock(2026, 11, 25, 12)
    assert store.mark_cooked(a)


def test_staples_are_never_bought_unasked(store, planner, week):
    store.set_staple("olja", True)
    names(store, ("2 msk olja", "olja"))
    week("A", "2 msk olja", "1 lök")
    planner.add_to_shopping(ticked(planner))
    assert listed(store) == ["1 lök"]
    planner.add_to_shopping(["olja"])
    assert listed(store) == ["1 lök", "2 msk olja"]


@pytest.mark.parametrize("seed", range(400))
def test_random_weeks_buy_exactly_what_is_needed(store, planner, seed):
    """Whatever order things are done in: after Handla, what's bought and on
    the list is what the dinners need. Removed dinners only leave behind what
    was already bought."""
    rng = random.Random(seed)
    for i in range(5):
        texts = [f"{rng.randint(1, 9) * 100} g färs"]
        texts += rng.choice([[], [f"{rng.randint(1, 4)} lök"], [texts[0]]])
        store.recipes.append(Recipe(f"R{i}", texts))
        for text in texts:
            if rng.random() < 0.7:
                store.names[text] = text.split()[-1]
    bought: dict[str, float] = {}

    def grams(texts):
        total = 0.0
        for text in texts:
            amounts = parse(text)
            if amounts.name == "färs":
                total += amounts.amounts.get("g", 0)
                total += amounts.amounts.get("kg", 0) * 1000
        return total

    def in_week():
        return {d.recipe_uid for d, _ in planner.open_dinners()}

    for _ in range(16):
        recipe = rng.choice(store.recipes)
        action = rng.choice(["add", "add", "remove", "shop", "shop", "merge", "buy"])
        if action == "add":
            planner.add(recipe)
        elif action == "remove":
            planner.remove(recipe.uid)
            bought.pop(recipe.uid, None)
        elif action == "merge":
            store.merge_duplicates()
        elif action == "buy":
            for item in store.open_items("shopping"):
                for uid, texts in item.sources.items():
                    bought[uid] = bought.get(uid, 0) + grams(texts)
            store.shopping.clear()
        else:
            planner.add_to_shopping(ticked(planner))
            need = sum(grams(r.ingredients) for _d, r in planner.open_dinners())
            have = grams(listed(store)) + sum(bought.values())
            assert have == pytest.approx(need)
            assert planner.to_buy() == []
            assert all(
                u in in_week()
                for i in store.open_items("shopping")
                for u in i.recipe_uids
            )
