"""Spelling fixed in the call that names a new item."""

from __future__ import annotations

import asyncio

from fp.ai import answers, products
from fp.domain.models import ShoppingItem


def name(hass, entry, *lines):
    hass.services.answers = [{"names": list(lines)}]
    asyncio.run(products.ProductNamer(hass, entry)._async_run())


def summaries(store):
    return [i.summary for i in store.shopping]


def test_answers_with_and_without_a_spelling():
    lines = [
        "1 | vetemjöl | pantry | Vetemjöl",
        "2 | parmesan | cheese | =",
        "3 | lök | fruit_veg",
        "4 | x | other |  2 Parmesan  ",
    ]
    assert answers.parse_spellings(lines) == {0: "Vetemjöl", 3: "2 Parmesan"}
    assert answers.parse_named(lines)[0] == ("vetemjöl", "pantry")


def test_new_spelling_is_fixed_and_merged(hass, store, entry):
    store.lists["shopping"] = [ShoppingItem("Vetemjöl"), ShoppingItem("Vete mjöl")]
    store.names = {"vetemjöl": "vetemjöl"}
    store.sections = {"vetemjöl": "pantry"}
    name(hass, entry, "1 | vetemjöl | pantry | Vetemjöl")
    assert summaries(store) == ["Vetemjöl"]


def test_known_spelling_is_fixed_without_the_ai(hass, store, entry):
    store.lists["shopping"] = [ShoppingItem("2 parmsan")]
    name(hass, entry, "1 | parmesan | cheese | 2 parmesan")
    assert summaries(store) == ["2 parmesan"]
    calls = len(hass.services.calls)
    store.lists["shopping"] = [ShoppingItem("2 parmsan")]
    asyncio.run(products.ProductNamer(hass, entry)._async_run())
    assert summaries(store) == ["2 parmesan"]
    assert len(hass.services.calls) == calls


def test_amounts_must_stay_as_written(hass, store, entry):
    store.lists["shopping"] = [ShoppingItem("2 parmsan")]
    name(hass, entry, "1 | parmesan | cheese | 1 parmesan")
    assert summaries(store) == ["2 parmsan"]


def test_what_you_edited_or_a_recipe_added_is_left_alone(hass, store, entry):
    store.lists["shopping"] = [
        ShoppingItem("Vete mjöl", edited=True),
        ShoppingItem("2 parmsan", recipe_uids=["r"], sources={"m": ["2 parmsan"]}),
    ]
    name(
        hass,
        entry,
        "1 | vetemjöl | pantry | Vetemjöl",
        "2 | parmesan | cheese | 2 parmesan",
    )
    assert sorted(summaries(store)) == ["2 parmsan", "Vete mjöl"]


def test_nothing_to_fix(hass, store, entry):
    store.lists["shopping"] = [ShoppingItem("Mjölk")]
    name(hass, entry, "1 | mjölk | dairy | =")
    assert summaries(store) == ["Mjölk"]
    assert store.spellings == {}


def test_the_ai_is_asked_for_a_spelling(hass, store, entry):
    store.lists["shopping"] = [ShoppingItem("parmsan")]
    name(hass, entry, "1 | parmesan | cheese")
    prompt = hass.services.calls[0]["instructions"]
    assert "<spelling>" in prompt
    assert "Vete mjöl" in prompt
    assert summaries(store) == ["parmsan"]
