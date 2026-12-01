"""Offer matching, on the headings of two stores' real flyers (2026-W49)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from fp.domain.models import Recipe, ShoppingItem
from fp.offer_lookup import OfferHit
from fp.offers import matching, models
from fp.offers.coordinator import OffersCoordinator
from fp.offers.websocket import reasons
import pytest

HEADINGS = """
Nudlar|Kaki|Handdiskmedel|Makaroner, Spaghetti|Digestivekex|Crème Fraiche|Tuggummi
Energidryck|Jordnötter|Allrengöringssvamp|Rödlök i nät|Champinjoner i ask|Tunnbröd|Kakor
Sirap|Fast potatis i påse|Kryddkorv|Apelsiner i nät|Ekologiska böngroddar i ask
Fryst mango|Räksallad|Julservetter|Frysta grönsaker|Västkustchips|Fruktdryck|Köttbullar
Äpplen Royal Gala|Fryst pommes|Plommontomater i ask|Riven Ost|Laktosfri vispgrädde
Rapsolja|Paprikamix i påse|Päron Migo 6-pack|Skärgårdskaka|Matpaj|Chokladkaka
Skivad julskinka|Bacon, stekfläsk|Kebab|Götene hushållsost|Julstjärna Jester
Dammsugarpåsar|LED Blockljus med timer|Fläskytterfilé|Benfri fläsklägg
Dammvippa refill|Grytbitar av gris|Färsk Minutfilé|Kycklingfärs|CCS Vårdande Handkräm
Fryst kryddad kyckling|Familjelasagne|Skinkstek|Rosor 9-pack|Ekologisk nötfärs
Västerbottensost®|Borgmästar-, & Kryddost|Läsk|Entrecôte i bit|LÄSK|HUSHÅLLSOST
PASTA KORTA FORMER|EKOLOGISKT BREGOTT|SKIVAT SMÖRGÅSPÅLÄGG|ORIENTALISKT BRÖD 4-PACK
RISIFRUTTI, MANNAFRUTTI|FRIES SUPER CRUNCH|EKOLOGISK NATURELL YOGHURT|SALAMISNACKS
DADLAR|SKIVAD OST|POLLY|BREGOTT|GOD JUL GLÖGG|BARS|SKIVAT BACON
GRANOLA HASSELNÖTTER & DADLAR|MUNKAR|RÖD- & VITKÅL|HYCINT|CHAMPINJONER 250G
EKOLOGISK POTATIS 900G|APELSINER|BANANER|KÅLROT & ROTSELLERI|PALSTERNACKA
PÄRON CONFERENCE 1KG|BLADSELLERI|PURJOLÖK|PÅGENLIMPAN|CALANDIVA
GRAVAD LAX, KALLRÖKT LAX|BLANDFÄRS|KASSLER|FÄRSK FLÄSKFILÉ
""".replace("\n", "|").split("|")
HEADINGS = [h for h in HEADINGS if h]


@pytest.mark.parametrize(
    ("product", "expected"),
    [
        ("ägg", []),
        ("sallad", []),
        ("nötter", []),
        ("kyckling", []),
        ("kycklingfilé", []),
        ("lax", []),
        ("ris", []),
        ("fil", []),
        ("lök", []),
        ("vitlök", []),
        ("mjölk", []),
        ("skinka", []),
        ("kaffe", []),
        ("rödlök", ["Rödlök i nät"]),
        ("purjolök", ["PURJOLÖK"]),
        ("crème fraiche", ["Crème Fraiche"]),
        ("champinjon", ["Champinjoner i ask", "CHAMPINJONER 250G"]),
        ("potatis", ["Fast potatis i påse", "EKOLOGISK POTATIS 900G"]),
        ("apelsin", ["Apelsiner i nät", "APELSINER"]),
        ("banan", ["BANANER"]),
        ("grädde", ["Laktosfri vispgrädde"]),
        ("olja", ["Rapsolja"]),
        ("pasta", ["PASTA KORTA FORMER"]),
        ("spaghetti", ["Makaroner, Spaghetti"]),
        ("bacon", ["Bacon, stekfläsk", "SKIVAT BACON"]),
        ("yoghurt", ["EKOLOGISK NATURELL YOGHURT"]),
        ("nötfärs", ["Ekologisk nötfärs"]),
        ("blandfärs", ["BLANDFÄRS"]),
        ("fläskfilé", ["FÄRSK FLÄSKFILÉ"]),
        ("fläskytterfilé", ["Fläskytterfilé"]),
        ("vitkål", ["RÖD- & VITKÅL"]),
        ("dadel", ["DADLAR"]),
        ("gravad lax", ["GRAVAD LAX, KALLRÖKT LAX"]),
        ("smör", []),
    ],
)
def test_real_headings(product, expected):
    found = [h for h in HEADINGS if matching.match_products(h, {product})]
    assert found == expected


def _offer(price, description, quantity="1 kg"):
    raw = {
        "id": "1",
        "heading": "BANANER",
        "pricing": {"price": price},
        "description": description,
    }
    return models.parse_offer(raw, "s")


def test_saving_per_kg_on_a_price_per_kg():
    offer = _offer(
        14.9,
        "För dig med WillysPlus 14,90 Per kg SPARA 9:00 PER KG ECUADOR "
        "Klass 1 Jämförpris 14:90 kr/kg • Max 3 kg/hushåll",
    )
    assert (offer.ordinary_price, offer.discount_percent) == (23.9, 38)


def test_saving_per_kg_on_a_price_per_piece_is_not_used():
    offer = _offer(45, "SPARA 9:00 PER KG Jämförpris 90:00 kr/kg")
    assert offer.discount_percent is None


class Lookup:
    """Offers for some products: name -> discount, or None if not stated."""

    min_discount = 10

    def __init__(self, **discounts):
        self.discounts = discounts

    def offers_for(self, product):
        if product not in self.discounts:
            return []
        return [
            OfferHit(
                store="ICA Kvantum Sannegården",
                chain="ICA Kvantum",
                heading=product,
                price=59,
                pieces=1,
                valid_until="",
                discount_percent=self.discounts[product],
            )
        ]


def test_suggestions_show_offers_without_a_stated_discount(store, planner, entry):
    store.names = {"1 kg fläsk": "fläsk", "1 tsk salt": "kryddsalt", "pasta": "pasta"}
    store.sections = {"1 kg fläsk": "meat", "1 tsk salt": "spices", "pasta": "pantry"}
    recipe = Recipe("A", ["1 tsk salt", "1 kg fläsk", "pasta"])
    store.recipes = [recipe]
    entry.runtime_data.offers = Lookup(fläsk=None, kryddsalt=None, pasta=23)
    asyncio.run(planner.async_plan())
    (suggestion,) = planner.as_json()["suggestions"]
    # The real deal, then what it's built on; not the salt.
    assert [(d["product"], d["deal"]) for d in suggestion["deals"]] == [
        ("pasta", True),
        ("fläsk", False),
    ]
    assert suggestion["deals"][1]["price"] == 59
    assert "ICA" not in suggestion["reason"]


def _coordinator(store, planner):
    data = SimpleNamespace(store=store, planner=planner)
    entry = SimpleNamespace(runtime_data=data)
    return SimpleNamespace(config_entry=entry)


def test_why_an_offer_concerns_you(store, planner):
    names = ["lax", "ris", "ägg", "mjöl", "smör", "ost"]
    store.names = {n: n for n in names}
    dinner, other = Recipe("Laxgryta", ["lax", "ris"]), Recipe("Kaka", ["ägg", "mjöl"])
    other.categories = ["Bakning"]
    store.recipes = [dinner, other]
    store.lists["shopping"] = [
        ShoppingItem("smör"),
        ShoppingItem("ost", status="completed"),
    ]
    asyncio.run(planner.async_plan())
    why = reasons(_coordinator(store, planner))
    nothing = {"on_list": False, "for": [], "in_recipes": False}
    assert why([]) == nothing
    assert why(["smör"]) == nothing | {"on_list": True}
    # In the basket already.
    assert why(["ost"]) == nothing
    assert why(["lax"]) == nothing | {"for": ["Laxgryta"], "in_recipes": True}
    assert why(["ägg"]) == nothing | {"in_recipes": True}


def test_names_from_deleted_recipes_do_not_count(store):
    store.names = {"2 ägg": "ägg", "1 l mjölk": "mjölk"}
    store.recipes = [Recipe("A", ["2 ägg"])]
    coordinator = OffersCoordinator.__new__(OffersCoordinator)
    coordinator.config_entry = SimpleNamespace(
        runtime_data=SimpleNamespace(store=store)
    )
    assert coordinator._product_names() == {"ägg"}
    store.recipes = []
    assert coordinator._product_names() == set()
