"""Swedish words: singular and plural, and what a text says besides the product."""

from __future__ import annotations

import re

WORD = re.compile(r"[^\W\d_]+")
# Numbers in a name matter: "mjölk 3 %" isn't "mjölk 0,5 %".
_TOKEN = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+")
# Plural and definite endings, longest first.
_ENDINGS = ("orna", "erna", "arna", "or", "er", "ar", "na", "en", "et", "n", "r")
_IRREGULAR = {"dadlar": "dadel", "morötter": "morot", "rötter": "rot", "nötter": "nöt"}

# How something is prepared or looks, which doesn't change what is bought.
PREPARATION = frozenset(
    [
        "finhackad",
        "finhackade",
        "finhackat",
        "hackad",
        "hackade",
        "hackat",
        "grovhackad",
        "grovhackade",
        "riven",
        "rivet",
        "rivna",
        "finriven",
        "finrivet",
        "finrivna",
        "skivad",
        "skivade",
        "skivat",
        "tunnskivad",
        "tunnskivade",
        "tärnad",
        "tärnade",
        "tärnat",
        "strimlad",
        "strimlade",
        "pressad",
        "pressade",
        "pressat",
        "skalad",
        "skalade",
        "delad",
        "delade",
        "smält",
        "smälta",
        "rumsvarm",
        "rumsvarmt",
        "stor",
        "stora",
        "stort",
        "liten",
        "litet",
        "små",
        "mellanstor",
        "mellanstora",
        "ca",
        "cirka",
    ]
)


def forms(word: str) -> set[str]:
    """The word, and what it may be the plural or definite form of."""
    result = {word}
    if word in _IRREGULAR:
        result.add(_IRREGULAR[word])
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            result.add(word[: -len(ending)])
    if word.endswith("or") and len(word) >= 5:
        result.add(word[:-2] + "a")
    return result


def same_word(a: str, b: str) -> bool:
    """Whether two words are the same, apart from their endings."""
    return a == b or a in forms(b) or b in forms(a)


def product_words(text: str) -> list[str]:
    """The words that say what to buy: no preparation, no extras.

    "schalottenlökar, finhackade (ca 2 st)" -> ["schalottenlökar"]
    """
    text = re.sub(r"\([^)]*\)", " ", text.casefold())
    text = re.split(r",(?!\d)|\+| till servering| efter smak", text)[0]
    found = [w for w in _TOKEN.findall(text) if w not in PREPARATION]
    return found if any(WORD.fullmatch(w) for w in found) else []


def same_product(a: str, b: str) -> bool:
    """Whether two texts (without amounts) are surely the same thing to buy.

    Careful on purpose: "vispgrädde" and "matlagningsgrädde" stay apart.
    Written apart or together is the same: "vete mjöl", "vete-mjöl", "vetemjöl".
    """
    words_a, words_b = product_words(a), product_words(b)
    if not words_a or not words_b:
        return False
    if len(words_a) == len(words_b) and all(
        same_word(x, y) for x, y in zip(words_a, words_b, strict=True)
    ):
        return True
    return same_word("".join(words_a), "".join(words_b))
