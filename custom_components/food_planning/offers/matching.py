"""Match offers to the household's own product names, in code.

Careful on purpose: a missed offer costs little, a wrong one makes all of
them doubtful. An offer is a product only when the product is what its
heading is about: "EKOLOGISK VISPGRÄDDE" is grädde, but "Räksallad" isn't
sallad, "Fryst kryddad kyckling" isn't kyckling, and "GRANOLA HASSELNÖTTER"
isn't nötter.
"""

from __future__ import annotations

from functools import lru_cache
import re

from ..domain.words import WORD, forms, same_word

# Products a compound ending in them still is: "VISPGRÄDDE" is grädde. For
# others it usually isn't: räksallad, tomatpasta, smörgåspålägg.
COMPOUND_HEADS = frozenset(
    [
        "grädde",
        "mjölk",
        "yoghurt",
        "olja",
        "färs",
        "ost",
        "smör",
        "korv",
        "bröd",
        "potatis",
        "tomat",
        "mjöl",
        "socker",
        "vinäger",
    ]
)
# Compounds that end in one of those, but are a different product.
DIFFERENT_PRODUCTS = frozenset(
    [
        "sötpotatis",
        "kokosmjölk",
        "havremjölk",
        "mandelmjölk",
        "sojamjölk",
        "kokosgrädde",
        "havregrädde",
        "sojagrädde",
        "drickyoghurt",
        "vegosmör",
        "jordnötssmör",
        "kryddsmör",
        "vitlökssmör",
        "kycklingkorv",
        "färskost",
        "mjukost",
        "messmör",
        "fläskkorv",
        "kaffegrädde",
        "tunnbröd",
        "knäckebröd",
        "potatismjöl",
        "vaniljsocker",
        "florsocker",
        "pärlsocker",
    ]
)
# A cut or a shape: "LAXFILÉ" and "LAXPORTIONER" are lax.
CUTS = frozenset({"filé", "file", "sida", "portion", "bit", "kub"})
# Words beside the product that don't make it something else.
NEUTRAL = frozenset(
    [
        "ekologisk",
        "ekologiskt",
        "ekologiska",
        "eko",
        "krav",
        "svensk",
        "svenskt",
        "svenska",
        "färsk",
        "färskt",
        "färska",
        "fryst",
        "frysta",
        "djupfryst",
        "djupfrysta",
        "laktosfri",
        "laktosfritt",
        "laktosfria",
        "riven",
        "rivet",
        "rivna",
        "skivad",
        "skivat",
        "skivade",
        "strimlad",
        "strimlat",
        "strimlade",
        "tärnad",
        "tärnat",
        "tärnade",
        "benfri",
        "benfritt",
        "benfria",
        "fast",
        "fasta",
        "stor",
        "stora",
        "hel",
        "hela",
        "naturell",
        "naturellt",
        "röd",
        "röda",
        "rött",
        "gul",
        "gula",
        "gult",
        "grön",
        "gröna",
        "grönt",
        "korta",
        "långa",
        "former",
        "klass",
        "kg",
        "g",
        "st",
        "pack",
    ]
)
_SEPARATORS = re.compile(r"[,;/&+]| och ", re.IGNORECASE)
# What comes after these says how it's packed or what it's served with.
_PREPOSITIONS = frozenset({"i", "med", "av", "från", "på", "à", "för"})
# Sizes: "250G", "6-pack".
_SIZE = re.compile(r"\d[\w.,-]*")


def words(text: str) -> list[str]:
    """The lowercase words of a text."""
    return WORD.findall(text.casefold())


@lru_cache(maxsize=8192)
def _parsed(text: str) -> tuple[str, ...]:
    return tuple(words(text))


@lru_cache(maxsize=8192)
def _parts(heading: str) -> tuple[tuple[str, ...], ...]:
    """The products a heading names, each as its words.

    One word after several is a flavor, not a product of its own: the dates
    in "GRANOLA HASSELNÖTTER & DADLAR".
    """
    parts = []
    for part in _SEPARATORS.split(_SIZE.sub(" ", heading)):
        found: list[str] = []
        for word in words(part):
            if word in _PREPOSITIONS:
                break
            found.append(word)
        if found and not (len(found) == 1 and parts and len(parts[0]) > 1):
            parts.append(tuple(found))
    return tuple(parts)


@lru_cache(maxsize=65536)
def _is(product_word: str, word: str) -> bool:
    """Whether a word is the product: itself, a cut of it, or a kind of it."""
    if same_word(product_word, word):
        return True
    word_forms = forms(word)
    if any(form == product_word + cut for form in word_forms for cut in CUTS):
        return True
    heads = forms(product_word) & COMPOUND_HEADS
    if not heads or word_forms & DIFFERENT_PRODUCTS:
        return False
    return any(form.endswith(head) for form in word_forms for head in heads)


def _describes(modifier: str, word: str) -> bool:
    """Whether a word says what the product's own description does."""
    return same_word(modifier, word) or word.endswith(modifier)


def matches(product: str, part: tuple[str, ...]) -> bool:
    """Whether a part of an offer's heading is this product."""
    if not (product_words := _parsed(product)):
        return False
    *modifiers, head = product_words
    for index in {0, len(part) - 1}:
        if not _is(head, part[index]):
            continue
        rest = part[:index] + part[index + 1 :]
        if all(any(_describes(m, w) for w in rest) for m in modifiers) and all(
            w in NEUTRAL or any(_describes(m, w) for m in modifiers) for w in rest
        ):
            return True
    return False


def match_products(heading: str, products: set[str]) -> list[str]:
    """The products an offer heading matches, the most specific ones.

    "Vispgrädde" is vispgrädde, not also grädde, when the household has both.
    """
    parts = _parts(heading)
    found = [p for p in products if any(matches(p, part) for part in parts)]

    def more_specific(product: str, other: str) -> bool:
        mine, theirs = _parsed(product), _parsed(other)
        return (
            product != other
            and len("".join(theirs)) > len("".join(mine))
            and _is(mine[-1], theirs[-1])
        )

    return sorted(p for p in found if not any(more_specific(p, o) for o in found))
