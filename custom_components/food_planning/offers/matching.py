"""Match offers to the household's own product names, in code.

An offer matches a product when its heading has the product as a word, or as
the last part of a compound word, since Swedish compounds put the main word
last: "VISPGRÄDDE" is grädde, but "SMÖRGÅSMAT" isn't smör. Plural endings
are ignored on both sides ("TOMATER" is tomat).
"""

from __future__ import annotations

from functools import lru_cache

from ..domain.words import WORD, forms, same_word

# Shorter products only match whole words: "ris" in "gris", "fil" in "profil".
MIN_COMPOUND = 4
# Short products that are safe as the last part of a compound.
SHORT_COMPOUNDS = frozenset({"ost", "lök", "ägg"})
# A cut or a shape: "LAXFILÉ" and "LAXPORTIONER" are lax.
CUTS = frozenset({"filé", "file", "sida", "portion", "bit", "kub"})

# Compounds that end in a product's name but are a different product.
DIFFERENT_PRODUCTS = frozenset(
    {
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
        "vitlök",
        "purjolök",
        "salladslök",
        "gräslök",
        "schalottenlök",
        "rödlök",
    }
)


def words(text: str) -> list[str]:
    """The lowercase words of a text."""
    return WORD.findall(text.casefold())


@lru_cache(maxsize=8192)
def _parsed(text: str) -> tuple[str, ...]:
    return tuple(words(text))


@lru_cache(maxsize=65536)
def _word_matches(product_word: str, word: str) -> bool:
    if same_word(product_word, word):
        return True
    word_forms = forms(word)
    if any(f == product_word + cut for f in word_forms for cut in CUTS):
        return True
    if word_forms & DIFFERENT_PRODUCTS:
        return False
    if len(product_word) < MIN_COMPOUND and product_word not in SHORT_COMPOUNDS:
        return False
    return any(f.endswith(product_word) for f in word_forms)


def matches(product: str, offer_words: tuple[str, ...]) -> bool:
    """Whether an offer (its heading's words) is this product."""
    product_words = _parsed(product)
    return bool(product_words) and all(
        any(_word_matches(p, w) for w in offer_words) for p in product_words
    )


def match_products(heading: str, products: set[str]) -> list[str]:
    """The products an offer heading matches, the most specific ones.

    "Finkrossade tomater" is krossade tomater, not also tomat, when the
    household has both.
    """
    offer_words = _parsed(heading)
    found = [p for p in products if matches(p, offer_words)]

    def more_specific(product: str, other: str) -> bool:
        mine, theirs = _parsed(product), _parsed(other)
        return (
            product != other
            and len("".join(theirs)) > len("".join(mine))
            and _word_matches(mine[-1], theirs[-1])
        )

    return sorted(p for p in found if not any(more_specific(p, o) for o in found))
