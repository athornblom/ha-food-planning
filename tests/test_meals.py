"""Plays whole weeks: shop, buy, cook, change your mind, forget to press Lagad."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
import random

from fp.domain.models import Recipe, ShoppingItem
from fp.domain.quantities import parse
import pytest

from homeassistant.util import dt as dt_util


def add(store, title, *ingredients, **kwargs):
    recipe = Recipe(title, list(ingredients), **kwargs)
    store.recipes.append(recipe)
    return recipe


def listed(store, status="needs_action"):
    return [i.summary for i in store.shopping if i.status == status]


def shop(store, *recipes, skip=()):
    """Handla, unticking what's in skip."""
    rows = store.shopping_rows(list(recipes))
    products = [
        r["key"]
        for r in rows
        if not r["staple"] and not r["on_list"] and r["key"] not in skip
    ]
    return store.shop(list(recipes), dt_util.now(), products=products)


def tick(store, *texts):
    for item in store.shopping:
        if not texts or item.summary in texts:
            item.status = "completed"
    store.refresh(dt_util.now())


def untick(store):
    for item in store.shopping:
        item.status = "needs_action"
    store.refresh(dt_util.now())


def clear(store):
    """Rensa korgen."""
    store.delete_items(
        "shopping", {i.uid for i in store.shopping if i.status == "completed"}
    )
    store.refresh(dt_util.now())


def ready(store):
    return [r.title for _, r in store.ready_meals()]


def on_list(store):
    return {r.title: store.progress(m) for m, r in store.meals_on_list()}


def test_from_list_to_bought_to_cooked(store, clock):
    a = add(store, "A", "500 g färs", "1 lök")
    assert shop(store, a) == 2
    assert on_list(store) == {"A": (0, 2)}
    tick(store, "1 lök")
    assert on_list(store) == {"A": (1, 2)}
    tick(store)
    assert (ready(store), on_list(store)) == (["A"], {})
    clear(store)
    assert ready(store) == ["A"]
    assert store.mark_cooked(a, dt_util.now())
    assert ready(store) == []
    assert store.last_cooked(a.uid)


def test_everything_at_home_is_ready_at_once(store, clock):
    a = add(store, "A", "500 g färs")
    assert shop(store, a, skip=["500 g färs"]) == 0
    assert ready(store) == ["A"]
    assert listed(store) == []


def test_what_is_at_home_is_not_waited_for(store, clock):
    a = add(store, "A", "500 g färs", "1 lök")
    shop(store, a, skip=["1 lök"])
    tick(store)
    assert ready(store) == ["A"]


def test_a_deleted_item_counts_as_not_needed(store, clock):
    a = add(store, "A", "500 g färs", "1 lök")
    shop(store, a)
    tick(store, "500 g färs")
    store.delete_items("shopping", {store.shopping[1].uid})
    store.refresh(dt_util.now())
    assert ready(store) == ["A"]


def test_deleting_everything_is_not_buying_it(store, clock):
    a = add(store, "A", "500 g färs", "1 lök")
    shop(store, a)
    store.shopping.clear()
    store.refresh(dt_util.now())
    assert (ready(store), on_list(store), store.meals) == ([], {}, [])


def test_ticked_by_mistake(store, clock):
    a = add(store, "A", "500 g färs")
    shop(store, a)
    tick(store)
    untick(store)
    assert (ready(store), on_list(store)) == ([], {"A": (0, 1)})
    store.shopping.clear()
    store.refresh(dt_util.now())
    assert store.meals == []


def test_two_recipes_share_an_item(store, clock):
    a, b = add(store, "A", "500 g färs"), add(store, "B", "300 g färs", "1 lök")
    shop(store, a, b)
    assert listed(store) == ["800 g färs", "1 lök"]
    tick(store, "800 g färs")
    assert ready(store) == ["A"]
    assert on_list(store) == {"B": (1, 2)}


def test_a_recipe_shopped_for_later_is_added(store, clock):
    a, b = add(store, "A", "500 g färs"), add(store, "B", "300 g färs")
    store.names = {"500 g färs": "färs", "300 g färs": "färs"}
    shop(store, a)
    shop(store, b)
    assert listed(store) == ["800 g färs"]


def test_different_kinds_of_a_product(store, clock):
    a, b = add(store, "A", "2 dl vispgrädde"), add(store, "B", "1 dl matlagningsgrädde")
    store.names = {"2 dl vispgrädde": "grädde", "1 dl matlagningsgrädde": "grädde"}
    shop(store, a)
    shop(store, b)
    assert listed(store) == ["2 dl vispgrädde", "1 dl matlagningsgrädde"]


def test_shopping_again_before_buying_changes_nothing(store, clock):
    a = add(store, "A", "500 g färs", "1 msk smör", "1 msk smör")
    for _ in range(3):
        shop(store, a)
    assert sorted(listed(store)) == ["2 msk smör", "500 g färs"]
    assert len(store.meals) == 1


@pytest.mark.parametrize("cleared", [False, True])
@pytest.mark.parametrize("cooked", [False, True])
def test_shopping_again_after_buying_starts_fresh(store, clock, cleared, cooked):
    """The flaw in 0.17: what was bought once was never asked about again."""
    a = add(store, "A", "500 g färs")
    shop(store, a)
    tick(store)
    if cleared:
        clear(store)
    if cooked:
        store.mark_cooked(a, dt_util.now())
    assert shop(store, a) == 1
    assert listed(store) == ["500 g färs"]
    assert (ready(store), on_list(store)) == ([], {"A": (0, 1)})


def test_removing_takes_unbought_food_off(store, clock):
    a, b = add(store, "A", "500 g färs"), add(store, "B", "300 g färs", "2 dl ris")
    shop(store, a, b)
    store.cancel(b.uid)
    assert listed(store) == ["500 g färs"]
    assert store.shopping[0].description == "A"
    assert on_list(store) == {"A": (0, 1)}


def test_removing_leaves_what_is_yours(store, clock):
    store.shopping.append(ShoppingItem("200 g färs"))
    a = add(store, "A", "500 g färs", "1 lök", "2 dl ris")
    shop(store, a)
    assert listed(store) == ["700 g färs", "1 lök", "2 dl ris"]
    store.shopping[1].summary = "5 lök"
    tick(store, "2 dl ris")
    store.cancel(a.uid)
    assert [i.summary for i in store.shopping] == ["200 g färs", "5 lök", "2 dl ris"]


def test_something_written_by_hand_is_enough_but_waited_for(store, clock):
    store.shopping.append(ShoppingItem("Mjölk"))
    a = add(store, "A", "2 dl mjölk")
    assert shop(store, a) == 0
    assert listed(store) == ["Mjölk"]
    assert (ready(store), on_list(store)) == ([], {"A": (0, 1)})
    tick(store)
    assert ready(store) == ["A"]
    b = add(store, "B", "1 dl mjölk")
    store.shopping.append(ShoppingItem("mjölk"))
    shop(store, b)
    store.cancel(b.uid)
    assert listed(store) == ["mjölk"]


def test_shopping_again_keeps_an_item_you_changed(store, clock):
    a = add(store, "A", "500 g färs", "1 lök")
    shop(store, a)
    store.shopping[0].summary = "600 g blandfärs"
    for _ in range(3):
        shop(store, a)
        assert sorted(listed(store)) == ["1 lök", "600 g blandfärs"]
        assert on_list(store) == {"A": (0, 2)}
    assert store.shopping[0].description == "A"
    tick(store)
    assert ready(store) == ["A"]


def test_staples(store, clock):
    store.set_staple("olja", True)
    store.names = {"2 msk olja": "olja"}
    a = add(store, "A", "2 msk olja", "1 lök")
    shop(store, a)
    assert listed(store) == ["1 lök"]
    tick(store)
    assert ready(store) == ["A"]


def test_forgetting_lagad(store, clock):
    """It goes away by itself, isn't suggested, and isn't "last cooked"."""
    a = add(store, "A", "500 g färs")
    clock(2026, 11, 23, 18)
    shop(store, a)
    tick(store)
    clock(2026, 12, 3, 17)
    store.refresh(dt_util.now())
    assert ready(store) == ["A"]
    clock(2026, 12, 3, 18)
    assert store.refresh(dt_util.now())
    assert ready(store) == []
    assert store.last_cooked(a.uid) is None
    assert store.last_eaten(a.uid).startswith("2026-11-23")


def test_never_shopped_stays_on_the_list(store, clock):
    a = add(store, "A", "500 g färs")
    shop(store, a)
    clock(2027, 1, 20, 18)
    store.refresh(dt_util.now())
    assert on_list(store) == {"A": (0, 1)}


def test_cooking_before_everything_is_bought(store, clock):
    a = add(store, "A", "500 g färs", "1 lök")
    shop(store, a)
    tick(store, "500 g färs")
    store.mark_cooked(a, dt_util.now())
    assert listed(store) == []
    assert (ready(store), on_list(store)) == ([], {})
    assert store.unmark_cooked(a, dt_util.now())
    assert listed(store) == ["1 lök"]
    assert on_list(store) == {"A": (1, 2)}


def test_undo_after_cooking(store, clock):
    a = add(store, "A", "500 g färs")
    shop(store, a)
    tick(store)
    clear(store)
    store.mark_cooked(a, dt_util.now())
    store.unmark_cooked(a, dt_util.now())
    assert ready(store) == ["A"]
    assert store.cooked == []


def test_cooked_twice_a_day_counts_once(store, clock):
    a = add(store, "A", "1 lök")
    assert store.mark_cooked(a, dt_util.now())
    assert not store.mark_cooked(a, dt_util.now())
    assert len(store.cooked) == 1
    clock(2026, 11, 25, 12)
    assert store.mark_cooked(a, dt_util.now())


def test_deleting_a_recipe(store, clock):
    a = add(store, "A", "500 g färs")
    shop(store, a)
    store.delete_recipe(a.uid)
    assert (listed(store), store.meals) == ([], [])


def test_chosen_ingredients(store, clock):
    a = add(store, "A", "500 g färs", "1 lök")
    assert store.shop_ingredients(a, ["1 lök", "not in it"], dt_util.now()) == 1
    assert listed(store) == ["1 lök"]


def test_meals_survive_a_restart(store, clock):
    a, b = add(store, "A", "500 g färs"), add(store, "B", "300 g färs")
    shop(store, a)
    tick(store)
    shop(store, b)
    asyncio.run(store.async_save())
    saved = json.loads(json.dumps(store._store.data))

    class Storage(type(store._store)):
        async def async_load(self):
            return saved

    from fp import store as module

    old, module.Store = module.Store, Storage
    try:
        again = asyncio.run(module.FoodPlanningStore.async_create(None))
    finally:
        module.Store = old
    assert ready(again) == ["A"]
    assert on_list(again) == {"B": (0, 1)}


def test_what_017_put_on_the_list_becomes_meals(store, clock):
    a, b = add(store, "A", "500 g färs", "1 lök"), add(store, "B", "300 g färs")
    # 0.16: only which recipes. 0.17: the ingredients, by recipe.
    store.lists["shopping"] = [
        ShoppingItem("800 g färs", recipe_uids=[a.uid, b.uid], description="A · B"),
        ShoppingItem("1 lök", recipe_uids=[a.uid], sources={a.uid: ["1 lök"]}),
        ShoppingItem("Mjölk"),
    ]
    store.meals_from_items(dt_util.now())
    store.refresh(dt_util.now())
    assert on_list(store) == {"A": (0, 2), "B": (0, 1)}
    store.cancel(a.uid)
    # Whose part of the 800 g isn't known, so it's left alone.
    assert listed(store) == ["800 g färs", "Mjölk"]
    tick(store, "800 g färs")
    assert ready(store) == ["B"]


# Suggestions


def test_shopping_for_a_suggestion_takes_it_out(store, planner):
    for i in range(5):
        add(store, f"R{i}", f"{i + 1} dl sak{chr(97 + i)}")
    asyncio.run(planner.async_plan(count=2))
    (_, first), (_, second) = planner.suggestions()
    shop(store, first)
    assert [r for _, r in planner.suggestions()] == [second]
    tick(store)
    store.mark_cooked(first, dt_util.now())
    assert [r for _, r in planner.suggestions()] == [second]


def test_new_suggestions_are_other_ones(store, planner):
    for i in range(6):
        add(store, f"R{i}")
    asyncio.run(planner.async_plan(count=3))
    before = {r.title for _, r in planner.suggestions()}
    asyncio.run(planner.async_plan(count=3))
    after = {r.title for _, r in planner.suggestions()}
    assert len(before) == len(after) == 3
    assert not before & after
    # And again when there are no others.
    asyncio.run(planner.async_plan(count=5))
    assert len(planner.suggestions()) == 5


def test_swap_and_remove(store, planner):
    for i in range(4):
        add(store, f"R{i}")
    asyncio.run(planner.async_plan(count=2))
    (_, first), (_, second) = planner.suggestions()
    new = planner.swap(first.uid)
    assert new.recipe_uid not in (first.uid, second.uid)
    assert planner.remove(second.uid)
    assert not planner.remove(second.uid)
    assert [s.recipe_uid for s, _ in planner.suggestions()] == [new.recipe_uid]


def test_eaten_is_not_suggested(store, planner, clock):
    a, b = add(store, "A", "1 lök"), add(store, "B")
    clock(2026, 11, 23, 8)
    shop(store, a)
    tick(store)
    clock(2026, 12, 4, 8)
    assert store.refresh(dt_util.now())
    assert store.meals == []
    asyncio.run(planner.async_plan(new_week=True))
    assert [d.recipe_uid for d in store.week.dinners] == [b.uid]
    assert [r.title for _, r in planner.suggestions()] == ["B"]


def test_tonight_is_something_bought(store, planner, clock):
    slow = add(store, "Slow", "1 lök", total_minutes=90)
    quick = add(store, "Quick", "2 dl ris", total_minutes=20)
    add(store, "Not bought", total_minutes=10)
    assert planner.tonight() is None
    shop(store, slow, quick)
    tick(store)
    clock(2026, 11, 24, 12)  # Tuesday
    assert planner.tonight() is quick
    clock(2026, 11, 28, 12)  # Saturday
    assert planner.tonight() is slow


def test_months_without_ever_pressing_lagad(store, planner, entry, clock):
    """Every week: suggest, shop, buy, clear. Never press Lagad."""
    for i in range(12):
        add(store, f"R{i}", f"{i + 1}00 g färs", f"{i + 1} dl sak{chr(97 + i)}")
    day = dt_util.now().replace(year=2026, month=11, day=23, hour=8, minute=0)
    previous: set[str] = set()
    for week in range(12):
        now = day + timedelta(days=7 * week)
        clock(now.year, now.month, now.day, now.hour)
        store.refresh(dt_util.now())
        asyncio.run(planner.async_plan(count=3, new_week=True))
        recipes = [r for _, r in planner.suggestions()]
        assert len(recipes) == 3, week
        assert not {r.title for r in recipes} & previous
        previous = {r.title for r in recipes}
        # Everything they need goes on the list, every time.
        assert shop(store, *recipes) == 6
        tick(store)
        assert set(ready(store)) >= previous
        clear(store)
        assert listed(store) == []
        # Nothing piles up: at most the last two weeks' dinners.
        assert len(ready(store)) <= 6
    assert store.cooked == []


def _grams(texts):
    total = 0.0
    for text in texts:
        amounts = parse(text)
        if amounts.name == "färs":
            total += amounts.amounts.get("g", 0) + amounts.amounts.get("kg", 0) * 1000
    return total


@pytest.mark.parametrize("seed", range(400))
def test_random_lives(store, clock, seed):
    """Whatever is done in whatever order: the list is what's left to buy for
    the meals on it, and a meal is ready exactly when nothing is left."""
    rng = random.Random(seed)
    for i in range(5):
        texts = [f"{rng.randint(1, 9) * 100} g färs"]
        texts += rng.choice([[], [f"{rng.randint(1, 4)} lök"], [texts[0]]])
        recipe = add(store, f"R{i}", *texts)
        for text in recipe.ingredients:
            if rng.random() < 0.7:
                store.names[text] = text.split()[-1]
    wanted: dict[str, float] = {}
    day = 1
    for _ in range(25):
        recipe = rng.choice(store.recipes)
        action = rng.choice(
            ["shop", "shop", "cancel", "cook", "undo", "tick", "clear", "merge", "day"]
        )
        if action == "shop":
            shop(store, recipe)
            meal = store.meal_for(recipe.uid)
            # Shopping always asks for everything.
            assert _grams(store.still_to_buy(meal)) == _grams(recipe.ingredients)
        elif action == "cancel":
            store.cancel(recipe.uid)
            assert store.meal_for(recipe.uid) is None
        elif action == "cook":
            store.mark_cooked(recipe, dt_util.now())
            assert store.meal_for(recipe.uid) is None
        elif action == "undo":
            store.unmark_cooked(recipe, dt_util.now())
        elif action == "tick" and store.shopping:
            rng.choice(store.shopping).status = "completed"
        elif action == "clear":
            clear(store)
        elif action == "merge":
            store.merge_duplicates()
        elif action == "day":
            day = min(day + rng.randint(0, 6), 28)
            clock(2026, 12, day, 12)
        store.refresh(dt_util.now())
        wanted = {
            m.uid: _grams(store.still_to_buy(m)) for m, _ in store.meals_on_list()
        }
        assert _grams(listed(store)) == pytest.approx(sum(wanted.values()))
        for meal in store.meals:
            if meal.cooked_at is None:
                assert (meal.ready_at is None) == bool(store.still_to_buy(meal))
        active = [m.recipe_uid for m in store.meals if m.cooked_at is None]
        assert len(active) == len(set(active))
        for item in store.open_items("shopping"):
            known = {m.uid for m in store.meals}
            assert all(uid in known for uid in item.sources if uid)
