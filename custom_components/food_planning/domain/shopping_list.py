"""The shopping list: adding, adding up, taking off and sorting."""

from __future__ import annotations

from .models import (
    RECIPE_SEPARATOR,
    SHOPPING,
    STATUS_COMPLETED,
    STATUS_NEEDS_ACTION,
    Meal,
    Recipe,
    ShoppingItem,
    name_key,
)
from .names import ProductNames
from .quantities import parse, total
from .sections import SECTIONS
from .words import same_product


class ShoppingList(ProductNames):
    """What to buy. Items know which meals they're for."""

    def __init__(self) -> None:
        """Start empty."""
        super().__init__()
        self.lists: dict[str, list[ShoppingItem]] = {SHOPPING: []}

    @property
    def shopping(self) -> list[ShoppingItem]:  # type: ignore[override]
        """The items."""
        return self.lists[SHOPPING]

    def get_item(self, list_name: str, uid: str) -> ShoppingItem | None:
        """Return the item with this uid from a list."""
        return next((i for i in self.lists[list_name] if i.uid == uid), None)

    def open_items(self, list_name: str) -> list[ShoppingItem]:
        """Return a list's items that haven't been ticked off."""
        return [i for i in self.lists[list_name] if i.status == STATUS_NEEDS_ACTION]

    def delete_items(self, list_name: str, uids: set[str]) -> None:
        """Delete items from a list."""
        self.lists[list_name][:] = [
            i for i in self.lists[list_name] if i.uid not in uids
        ]

    def move_item(self, list_name: str, uid: str, previous_uid: str | None) -> bool:
        """Move an item to just after previous_uid, or first if None.

        Returns False if the item does not exist.
        """
        items = self.lists[list_name]
        item = self.get_item(list_name, uid)
        if item is None:
            return False
        items.remove(item)
        index = next(
            (i + 1 for i, other in enumerate(items) if other.uid == previous_uid),
            0 if previous_uid is None else len(items),
        )
        items.insert(index, item)
        return True

    def sort_shopping(self) -> bool:
        """Order the open shopping items by store section, keeping the order
        within a section. Items without a known section go last. Returns True
        if the order changed.
        """
        order = {section: i for i, section in enumerate(SECTIONS)}
        unknown = len(order)
        items = self.shopping
        open_items = [i for i in items if i.status != STATUS_COMPLETED]
        done = [i for i in items if i.status == STATUS_COMPLETED]
        open_items.sort(
            key=lambda i: order.get(self.product_section(i.summary) or "", unknown)
        )
        new = open_items + done
        if [i.uid for i in new] == [i.uid for i in items]:
            return False
        items[:] = new
        return True

    def put_on_list(
        self, meal: Meal, recipe: Recipe, texts: list[str], *, merge: bool = True
    ) -> None:
        """Add a meal's ingredients; the same thing for another is added up."""
        for text in texts:
            item = ShoppingItem(
                text,
                description=recipe.title,
                recipe_uids=[recipe.uid],
                sources={meal.uid: [text]},
            )
            self.shopping.append(item)
            if merge:
                self._merge_into_existing(item)

    def take_off_list(self, meal: Meal, recipe: Recipe | None) -> list[str]:
        """Take a meal's unbought ingredients off the list. Returns them.

        What others need stays, and so do items the user changed or bought.
        """
        taken: list[str] = []
        for item in self.open_items(SHOPPING):
            item.waiting = [uid for uid in item.waiting if uid != meal.uid]
            if not (mine := item.sources.get(meal.uid)):
                continue
            untouched = self._untouched(item)
            del item.sources[meal.uid]
            item.recipe_uids = [u for u in item.recipe_uids if u != meal.recipe_uid]
            names = (item.description or "").split(RECIPE_SEPARATOR)
            item.description = (
                RECIPE_SEPARATOR.join(
                    n for n in names if recipe is None or n != recipe.title
                )
                or None
            )
            if not untouched:
                # Changed by the user: theirs now, whatever it says.
                item.added_up = ""
                continue
            taken += mine
            rest = [t for source in item.sources.values() for t in source]
            if not rest:
                self.delete_items(SHOPPING, {item.uid})
                continue
            text = total(rest)
            self.carry_name(item.summary, text)
            item.summary = item.added_up = text
        return taken

    def edited_items(self, meal: Meal) -> list[tuple[ShoppingItem, list[str]]]:
        """The meal's open items that the user has changed."""
        return [
            (item, list(texts))
            for item in self.open_items(SHOPPING)
            if (texts := item.sources.get(meal.uid)) and not self._untouched(item)
        ]

    def keep_for(
        self, item: ShoppingItem, meal: Meal, recipe: Recipe, texts: list[str]
    ) -> None:
        """Let an item the user changed be for a meal, as it is."""
        item.sources[meal.uid] = texts
        item.added_up = ""
        if recipe.uid not in item.recipe_uids:
            item.recipe_uids.append(recipe.uid)
        names = [n for n in (item.description or "").split(RECIPE_SEPARATOR) if n]
        if recipe.title not in names:
            item.description = RECIPE_SEPARATOR.join([*names, recipe.title])

    def fix_spelling(self) -> bool:
        """Spell items as the AI said, if the user wrote them and hasn't
        changed them since. Returns whether any was."""
        fixed = False
        for item in self.open_items(SHOPPING):
            if item.edited or item.recipe_uids or item.sources:
                continue
            spelling = self.spellings.get(name_key(item.summary))
            if spelling is None or spelling == item.summary:
                continue
            self.carry_name(item.summary, spelling)
            item.summary = spelling
            fixed = True
        return fixed

    def still_to_buy(self, meal: Meal) -> list[str]:
        """The meal's ingredients in open items."""
        left = []
        for item in self.open_items(SHOPPING):
            left += item.sources.get(meal.uid, [])
            left += [item.summary] * item.waiting.count(meal.uid)
        return left

    def on_list_by_hand(self, text: str) -> ShoppingItem | None:
        """What someone wrote for just this ("Mjölk"), which is enough."""
        name = parse(text).name
        return next(
            (
                i
                for i in self.open_items(SHOPPING)
                if not i.recipe_uids
                and not (written := parse(i.summary)).amounts
                and same_product(name, written.name)
            ),
            None,
        )

    def _same_thing(self, a: ShoppingItem, b: ShoppingItem) -> bool:
        name_a, name_b = self.product_name(a.summary), self.product_name(b.summary)
        if name_a and name_b and name_a != name_b:
            return False
        return same_product(parse(a.summary).name, parse(b.summary).name)

    def _merge_into_existing(self, item: ShoppingItem) -> ShoppingItem | None:
        """Add an item to an earlier open one for the same thing, if any."""
        for other in self.open_items(SHOPPING):
            if other is item:
                break  # into earlier ones, so their order and wording stay
            if not self._same_thing(other, item):
                continue
            untouched = self._untouched(other) and self._untouched(item)
            for part in (other, item):
                if not part.sources:
                    part.sources = {"": [part.summary]}
            text = total([other.summary, item.summary])
            self.carry_name(other.summary, text)
            self.carry_name(item.summary, text)
            other.summary = text
            other.added_up = text if untouched else ""
            names = (other.description or "").split(RECIPE_SEPARATOR)
            names += (item.description or "").split(RECIPE_SEPARATOR)
            other.description = (
                RECIPE_SEPARATOR.join(dict.fromkeys(n for n in names if n)) or None
            )
            other.recipe_uids = list(
                dict.fromkeys(other.recipe_uids + item.recipe_uids)
            )
            other.waiting += item.waiting
            for uid, texts in item.sources.items():
                other.sources.setdefault(uid, []).extend(texts)
            self.delete_items(SHOPPING, {item.uid})
            return other
        return None

    @staticmethod
    def _untouched(item: ShoppingItem) -> bool:
        """Whether the text is what the sources say, not changed by the user."""
        if item.added_up is not None:
            return item.summary == item.added_up
        texts = [t for source in item.sources.values() for t in source]
        return texts in ([], [item.summary])

    def merge_duplicates(self) -> bool:
        """Add up open items that are the same thing. True if any were."""
        merged = False
        for item in self.open_items(SHOPPING):
            if any(i is item for i in self.shopping):
                merged |= self._merge_into_existing(item) is not None
        return merged
