"""Amounts in ingredients: reading, adding and writing them.

"2,5 dl grädde" is 2.5 dl of "grädde". Amounts that can be converted are
added ("2 msk" + "15 ml" = "3 msk"); others are listed ("2 st + 200 g").
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

# Unit -> (what it measures, how much in that measure's base unit).
_UNITS: dict[str, tuple[str, float]] = {
    "krm": ("volume", 1),
    "ml": ("volume", 1),
    "tsk": ("volume", 5),
    "cl": ("volume", 10),
    "msk": ("volume", 15),
    "dl": ("volume", 100),
    "l": ("volume", 1000),
    "g": ("weight", 1),
    "hg": ("weight", 100),
    "kg": ("weight", 1000),
    "st": ("count", 1),
    "": ("count", 1),
}
_ALIASES = {
    "gram": "g",
    "kilo": "kg",
    "liter": "l",
    "matsked": "msk",
    "matskedar": "msk",
    "tesked": "tsk",
    "teskedar": "tsk",
    "kryddmått": "krm",
    "deciliter": "dl",
    "stycken": "st",
    "klyftor": "klyfta",
    "förpackningar": "förpackning",
    "förp": "förpackning",
    "paket": "förpackning",
    "burkar": "burk",
    "krukor": "kruka",
    "knippen": "knippe",
    "påsar": "påse",
    "askar": "ask",
    "skivor": "skiva",
    "nypor": "nypa",
}
_PLURALS = {
    "klyfta": "klyftor",
    "förpackning": "förpackningar",
    "burk": "burkar",
    "kruka": "krukor",
    "knippe": "knippen",
    "påse": "påsar",
    "ask": "askar",
    "skiva": "skivor",
    "nypa": "nypor",
    "näve": "nävar",
}
_OTHER_UNITS = frozenset(_PLURALS) | {"bunt", "flaska", "tub", "tärning"}
_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3}
_NUMBER = r"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?\s?[½¼¾⅓⅔]|\d+(?:[.,]\d+)?|[½¼¾⅓⅔])"
_AMOUNT_RE = re.compile(
    rf"^(?:ca\.?|cirka)?\s*({_NUMBER})(?:\s*[-–]\s*({_NUMBER}))?\s*([^\W\d_]+)?\.?(?=\s|$)",
    re.IGNORECASE,
)


@dataclass
class Ingredient:
    """What a text says: amounts by unit, and what of."""

    name: str
    # Unit -> amount, in the order they were written.
    amounts: dict[str, float] = field(default_factory=dict)


def _number(text: str) -> float:
    text = text.strip().replace(",", ".")
    total = 0.0
    for sign, value in _FRACTIONS.items():
        if sign in text:
            total += value
            text = text.replace(sign, "")
    for part in text.split():
        if "/" in part:
            over, under = part.split("/")
            total += float(over) / float(under) if float(under) else 0
        else:
            total += float(part)
    return total


def parse(text: str) -> Ingredient:
    """Read an ingredient or a list item."""
    rest = " ".join(text.split())
    amounts: dict[str, float] = {}
    while match := _AMOUNT_RE.match(rest):
        low, high, word = match.groups()
        unit = (word or "").casefold()
        unit = _ALIASES.get(unit, unit)
        known = unit in _UNITS or unit in _OTHER_UNITS
        if word and not known and match.end(2 if high else 1) == match.start(3):
            break  # "7up"
        end = match.end() if known else match.end(2) if high else match.end(1)
        # A range needs its larger amount bought.
        amount = _number(high or low)
        if amount <= 0:
            break
        unit = unit if known else ""
        amounts[unit] = amounts.get(unit, 0) + amount
        rest = rest[end:].strip()
        if not rest.startswith("+ ") or not _AMOUNT_RE.match(rest[2:]):
            break
        rest = rest[2:]
    return Ingredient(rest, amounts) if rest else Ingredient(" ".join(text.split()), {})


def add(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    """Add amounts. Nothing is lost: what can't be converted is kept apart."""
    result = dict(a)
    for unit, amount in b.items():
        kind, size = _UNITS.get(unit, (unit, 1))
        for other in result:
            other_kind, other_size = _UNITS.get(other, (other, 1))
            if other_kind == kind:
                result[other] += amount * size / other_size
                break
        else:
            result[unit] = amount
    return result


def _readable(unit: str, amount: float) -> tuple[str, float]:
    """The same amount in a handier unit ("1000 g" -> "1 kg")."""
    for small, big, limit in (("g", "kg", 1000), ("ml", "dl", 100), ("dl", "l", 10)):
        if unit == small and amount >= limit:
            unit, amount = (
                big,
                amount * _UNITS[small][1] / _UNITS[big][1],
            )
    return unit, amount


def format_amounts(amounts: dict[str, float]) -> str:
    """ "2 st + 200 g" """
    parts = []
    for unit, amount in amounts.items():
        unit, amount = _readable(unit, amount)
        number = f"{round(amount, 2):g}".replace(".", ",")
        if amount > 1:
            unit = _PLURALS.get(unit, unit)
        parts.append(f"{number} {unit}".strip())
    return " + ".join(parts)


def write(ingredient: Ingredient) -> str:
    """The text for a list item."""
    return f"{format_amounts(ingredient.amounts)} {ingredient.name}".strip()


def total(texts: list[str]) -> str:
    """One text for several amounts of the same thing.

    Keeps the only text as it was written.
    """
    if len(texts) == 1:
        return texts[0]
    parsed = [parse(t) for t in texts]
    amounts: dict[str, float] = {}
    for item in parsed:
        amounts = add(amounts, item.amounts)
    return write(Ingredient(min((i.name for i in parsed), key=len), amounts))
