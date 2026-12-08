"""Amounts, words and offer matching."""

from __future__ import annotations

import time

from conftest import ROOT
from fp.domain import quantities, words
from fp.offers import matching
import pytest


@pytest.mark.parametrize(
    ("text", "amounts", "name"),
    [
        ("500 g köttfärs", {"g": 500}, "köttfärs"),
        ("2,5 dl matlagningsgrädde", {"dl": 2.5}, "matlagningsgrädde"),
        ("½ citron, juicen", {"": 0.5}, "citron, juicen"),
        ("1/2 dl vetemjöl", {"dl": 0.5}, "vetemjöl"),
        ("1 1/2 dl mjölk", {"dl": 1.5}, "mjölk"),
        ("1½ dl mjölk", {"dl": 1.5}, "mjölk"),
        ("2-3 msk olja", {"msk": 3}, "olja"),
        ("ca 600 g kyckling", {"g": 600}, "kyckling"),
        ("2 finhackade schalottenlökar", {"": 2}, "finhackade schalottenlökar"),
        ("2 klyftor vitlök", {"klyfta": 2}, "vitlök"),
        ("2 st + 200 g gul lök", {"st": 2, "g": 200}, "gul lök"),
        ("4 kycklingfiléer (ca 600 g)", {"": 4}, "kycklingfiléer (ca 600 g)"),
        ("2 msk olivolja + extra", {"msk": 2}, "olivolja + extra"),
        ("Mjölk", {}, "Mjölk"),
        ("salt", {}, "salt"),
        ("500 g", {}, "500 g"),
        ("7up", {}, "7up"),
        ("0 g socker", {}, "0 g socker"),
        ("1/0 dl x", {}, "1/0 dl x"),
        ("", {}, ""),
    ],
)
def test_parse(text, amounts, name):
    parsed = quantities.parse(text)
    assert (parsed.amounts, parsed.name) == (pytest.approx(amounts), name)


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (["500 g köttfärs", "500 g köttfärs"], "1 kg köttfärs"),
        (["2 msk olivolja", "15 ml olivolja"], "3 msk olivolja"),
        (["2 st gul lök", "200 g gul lök"], "2 st + 200 g gul lök"),
        (["2 st + 200 g lök", "1 lök"], "3 st + 200 g lök"),
        (["1 klyfta vitlök", "2 klyftor vitlök"], "3 klyftor vitlök"),
        (["Mjölk", "2 dl mjölk"], "2 dl Mjölk"),
        (["2 finhackade lökar"], "2 finhackade lökar"),
    ],
)
def test_total(texts, expected):
    assert quantities.total(texts) == expected


def test_writing_and_reading_gives_the_same_amount():
    for text in ("1,5 dl mjölk", "2 st + 200 g lök", "3 klyftor vitlök", "4 ägg"):
        assert quantities.write(quantities.parse(text)) == text


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("finhackade schalottenlökar", "schalottenlök", True),
        ("olivolja + extra till servering", "olivolja", True),
        ("Bananer", "banan", True),
        ("paprikor", "paprika", True),
        ("morötter", "morot", True),
        ("vispgrädde", "matlagningsgrädde", False),
        ("röd paprika", "gul paprika", False),
        ("krossade tomater", "tomater", False),
        ("vitlök", "vitlökspulver", False),
        ("grädde", "crème fraiche", False),
        ("Mjölk 3 %", "Mjölk 0,5 %", False),
        ("Mjölk 3 %", "mjölk 3%", True),
        ("färsk pasta", "pasta", False),
        ("färsk basilika", "basilika", False),
        ("Vete mjöl", "Vetemjöl", True),
        ("vete-mjöl", "vetemjöl", True),
        ("röd lök", "rödlökar", True),
        ("vispgrädde", "grädde", False),
        ("mjölk 3 %", "mjölk 0,5 %", False),
        ("500", "500", False),
    ],
)
def test_same_product(a, b, same):
    assert words.same_product(a, b) is same


@pytest.mark.parametrize(
    ("product", "heading", "expected"),
    [
        ("lök", "VITLÖK", False),
        ("vitlök", "VITLÖK", True),
        ("gul lök", "GUL LÖK", True),
        ("ost", "FÄRSKOST", False),
        ("ris", "GRISKÖTT", False),
        ("fil", "GRÄDDFIL", False),
        ("potatis", "SÖTPOTATIS", False),
        ("paprika", "PAPRIKOR", True),
        ("morot", "MORÖTTER", True),
        ("kycklingfilé", "KYCKLINGFILÉER", True),
    ],
)
def test_offers(product, heading, expected):
    assert bool(matching.match_products(heading, {product})) is expected


def test_most_specific_product_wins():
    products = {"tomat", "krossade tomater"}
    assert matching.match_products("FINKROSSADE TOMATER", products) == [
        "krossade tomater"
    ]


def test_matching_many_offers_is_fast():
    products = {f"färsk vara{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(400)}
    start = time.perf_counter()
    for i in range(800):
        matching.match_products(f"EKOLOGISK VARA {i % 50} ARLA", products)
    assert time.perf_counter() - start < 1.5


def test_the_rules_know_nothing_of_home_assistant():
    for path in (ROOT / "domain").glob("*.py"):
        assert "homeassistant" not in path.read_text(), path.name


def test_only_the_gateway_calls_the_ai():
    callers = [p.name for p in ROOT.rglob("*.py") if '"ai_task",' in p.read_text()]
    assert callers == ["gateway.py"]
