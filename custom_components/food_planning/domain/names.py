"""Product names, store sections and what the household always has."""

from __future__ import annotations

from .models import ALWAYS_AVAILABLE, Recipe, ShoppingItem, name_key
from .quantities import parse
from .words import product_words


class ProductNames:
    """What ingredients and list items are, whatever they're written like."""

    recipes: list[Recipe]
    shopping: list[ShoppingItem]

    def __init__(self) -> None:
        """Start empty."""
        # Item text (see name_key) -> product name, e.g. "2 finhackade
        # schalottenlökar" -> "schalottenlök". Filled by the AI once per new
        # text; what to buy is grouped by product name.
        self.names: dict[str, str] = {}
        # The same without amounts, worked out when names has changed.
        self._bare: dict[str, str] = {}
        self._bare_for: tuple[int, int] | None = None
        # Item text (see name_key) -> store section (see SECTIONS).
        self.sections: dict[str, str] = {}
        # Products the household always has: not bought unless asked for.
        self.staples: list[str] = []
        # Item text (see name_key) -> how it is spelled right, e.g. "vete mjöl"
        # -> "Vetemjöl". From the AI, along with the name.
        self.spellings: dict[str, str] = {}

    def product_name(self, text: str) -> str | None:
        """The product name for an item's text, if known."""
        if (name := self.names.get(name_key(text))) is not None:
            return name
        # "3 msk olivolja" is what "olivolja" or "2 msk olivolja" is.
        return self._names_without_amount().get(name_key(parse(text).name))

    def product_section(self, text: str) -> str | None:
        """The store section of an item's text, if known."""
        if (section := self.sections.get(name_key(text))) is not None:
            return section
        name = self.product_name(text)
        if not name or name == ALWAYS_AVAILABLE:
            return None
        return next(
            (
                self.sections[k]
                for k, n in self.names.items()
                if n == name and k in self.sections
            ),
            None,
        )

    def _names_without_amount(self) -> dict[str, str]:
        if self._bare_for != (id(self.names), len(self.names)):
            self._bare = {name_key(parse(k).name): n for k, n in self.names.items()}
            self._bare_for = (id(self.names), len(self.names))
        return self._bare

    def carry_name(self, old_text: str, new_text: str) -> None:
        """Give a rewritten item (new amount, merged) its old product name."""
        if (name := self.product_name(old_text)) is not None:
            self.names.setdefault(name_key(new_text), name)
        if (section := self.sections.get(name_key(old_text))) is not None:
            self.sections.setdefault(name_key(new_text), section)

    def prune_names(self) -> None:
        """Forget names of texts no longer on any recipe or list."""
        used = {name_key(t) for r in self.recipes for t in r.ingredients}
        used.update(name_key(i.summary) for i in self.shopping)
        self.names = {k: v for k, v in self.names.items() if k in used}
        self.sections = {k: v for k, v in self.sections.items() if k in used}
        self.spellings = {k: v for k, v in self.spellings.items() if k in used}

    def remember_spelling(self, text: str, spelling: str) -> bool:
        """Keep a corrected spelling, if it only corrects the spelling.

        Its amounts must be the same as written. Returns whether it was kept.
        """
        if name_key(spelling) == name_key(text) and spelling == text:
            return False
        if parse(spelling).amounts != parse(text).amounts:
            return False
        self.spellings[name_key(text)] = spelling
        return True

    def product_key(self, text: str) -> str:
        """The product name of an item's text, or the text if it has none yet."""
        return self.product_name(text) or name_key(text)

    def is_staple(self, text: str) -> bool:
        """Something the household always has, or that needn't be bought."""
        key = self.product_key(text)
        # Also by text: it may have been marked before it got its name.
        return (
            key == ALWAYS_AVAILABLE
            or key in self.staples
            or name_key(text) in self.staples
        )

    def set_staple(self, product: str, staple: bool) -> None:
        """Remember (or forget) that the household always has a product."""
        if not staple:
            self.staples = [s for s in self.staples if s != product]
        elif product and product != ALWAYS_AVAILABLE and product not in self.staples:
            self.staples.append(product)

    def relevant_names(self, texts: list[str], limit: int) -> list[str]:
        """Product names to show the AI: those resembling the texts first."""
        names = sorted({n for n in self.names.values() if n != ALWAYS_AVAILABLE})
        text = " ".join(" ".join(product_words(t)) for t in texts)
        words = text.split()

        def resembles(name: str) -> bool:
            return name in text or any(
                word[:4] == part[:4] for word in words for part in name.split()
            )

        return sorted(names, key=lambda n: not resembles(n))[:limit]
