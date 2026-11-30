"""Veckans middagar: a few dinner suggestions for the week, from saved recipes.

A loose pool, not a schedule: no days, nothing to keep up to date. The
user's choices always win: pinned and added dinners are kept when the plan
is made again, removed ones aren't suggested again that week.

Recipes are scored in code (quick, not cooked lately, on offer
when the offers module is on), and the best ones that make a varied week
are picked, with a short reason for each. No AI is involved.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import random
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.util import dt as dt_util

from .const import (
    CONF_WEEKLY,
    CONF_WEEKLY_COUNT,
    CONF_WEEKLY_DAY,
    CONF_WEEKLY_TIME,
    DEFAULT_WEEKLY,
    DEFAULT_WEEKLY_COUNT,
    DEFAULT_WEEKLY_DAY,
    DEFAULT_WEEKLY_TIME,
    WEEKDAYS,
)
from .domain.models import (
    ALWAYS_AVAILABLE,
    SHOPPING,
    Recipe,
    ShoppingItem,
    WeekDinner,
    WeekPlan,
    name_key,
)
from .domain.quantities import parse, total
from .domain.sections import SECTIONS
from .domain.words import same_product
from .offer_lookup import OfferHit, is_deal
from .store import FoodPlanningStore

if TYPE_CHECKING:
    from .data import FoodPlanningConfigEntry

_LOGGER = logging.getLogger(__name__)

QUICK_MINUTES = 30
# Not suggested again within this many days of being cooked.
RECENT_DAYS = 14
# How much a dinner loses for each one already picked with the same meat.
REPEAT_PENALTY = 2.0
# Sections whose offers make a dinner (meat, fish...), not just garnish it.
MAIN_SECTIONS = frozenset({"meat", "fish", "deli", "cheese"})
DINNER_CATEGORIES = frozenset(
    {"middag", "huvudrätt", "huvudrätter", "dinner", "main", "main course"}
)
OTHER_MEALS = frozenset(
    {
        "frukost",
        "förrätt",
        "efterrätt",
        "dessert",
        "bakning",
        "plockmat",
        "mellanmål",
        "breakfast",
        "starter",
        "baking",
        "finger food",
        "snack",
    }
)
# Wait this long after a restart before planning a missed week, so the AI
# integration is loaded.
STARTUP_DELAY = 120

EVENT_PLANNED = "planned"
EVENT_COOKED = "cooked"
EVENT_TYPES = [EVENT_PLANNED, EVENT_COOKED]

TEXTS = {
    "sv": {
        "quick": "snabb, {minutes} min",
        "long_ago": "inte lagad på länge",
        "never": "inte lagad än",
        "deal": "{name} {discount} på {chain}",
        "offer": "{name} på extrapris på {chain}",
    },
    "en": {
        "quick": "quick, {minutes} min",
        "long_ago": "not cooked for a while",
        "never": "not cooked yet",
        "deal": "{name} {discount} at {chain}",
        "offer": "{name} on offer at {chain}",
    },
}


def week_id(
    now: datetime | None = None, weekday: int = 0, at: tuple[int, int] = (0, 0)
) -> str:
    """The plan's week, e.g. "2026-W46".

    It starts at the planning time, not on Monday: a week planned on Sunday
    is the one that begins the next day, where most of its days are.
    """
    local = dt_util.as_local(now or dt_util.now())
    start = local.replace(hour=at[0], minute=at[1], second=0, microsecond=0)
    start -= timedelta(days=(local.weekday() - weekday) % 7)
    if start > local:
        start -= timedelta(days=7)
    year, week, _ = (start + timedelta(days=3)).isocalendar()
    return f"{year}-W{week:02d}"


def is_dinner(recipe: Recipe) -> bool:
    """A recipe that could be a dinner, judged by its categories.

    One category that says dinner is enough. Otherwise a cake or a breakfast
    isn't one, whatever else it's filed under; anything unknown is.
    """
    names = {c.casefold() for c in recipe.categories}
    return bool(names & DINNER_CATEGORIES) or not names & OTHER_MEALS


def format_discount(hit: OfferHit) -> str:
    """ "−20 %", or the price when the discount isn't known."""
    if hit.discount_percent is not None:
        return f"−{hit.discount_percent} %"
    price = f"{hit.price:.2f}".replace(".", ":").removesuffix(":00")
    return f"{hit.pieces} för {price}" if hit.pieces > 1 else f"{price}:-"


@dataclass
class Candidate:
    """A recipe with its score and what speaks for it."""

    recipe: Recipe
    score: float
    deals: list[tuple[str, OfferHit]] = field(default_factory=list)
    offers: list[tuple[str, OfferHit]] = field(default_factory=list)
    last_cooked: datetime | None = None


class WeeklyPlanner:
    """Makes and changes the week's dinner suggestions."""

    def __init__(self, hass: HomeAssistant, entry: FoodPlanningConfigEntry) -> None:
        """Initialize the planner."""
        self._hass = hass
        self._entry = entry
        self._unsubs: list[CALLBACK_TYPE] = []
        # How many dinners the last plan added; the dashboard says when none.
        self.last_added = 0
        self._event_listeners: list[Callable[[str, dict[str, Any]], None]] = []

    @property
    def _store(self) -> FoodPlanningStore:
        return self._entry.runtime_data.store

    @property
    def enabled(self) -> bool:
        """Whether the weekly plan is turned on."""
        return bool(self._entry.options.get(CONF_WEEKLY, DEFAULT_WEEKLY))

    @property
    def _weekday(self) -> int:
        day = self._entry.options.get(CONF_WEEKLY_DAY, DEFAULT_WEEKLY_DAY)
        return WEEKDAYS.index(day) if day in WEEKDAYS else 0

    @property
    def _time(self) -> tuple[int, int]:
        value = self._entry.options.get(CONF_WEEKLY_TIME, DEFAULT_WEEKLY_TIME)
        try:
            hour, minute = (int(p) for p in str(value).split(":")[:2])
        except ValueError:
            return 7, 0
        return hour, minute

    @property
    def week(self) -> str:
        """The week it is now, counted from the planning time."""
        return week_id(None, self._weekday, self._time)

    @property
    def _planned(self) -> bool:
        plan = self._store.week
        return plan.week == self.week and plan.created is not None

    def _texts(self) -> dict[str, str]:
        return TEXTS.get(self._store.language, TEXTS["en"])

    # Scheduling

    @callback
    def async_start(self) -> None:
        """Plan every week at the configured time; catch up after a restart."""
        if not self.enabled:
            return
        hour, minute = self._time
        weekday = self._weekday

        @callback
        def _at_time(now: datetime) -> None:
            if dt_util.as_local(now).weekday() == weekday:
                self._run_new_week()

        self._unsubs.append(
            async_track_time_change(
                self._hass, _at_time, hour=hour, minute=minute, second=0
            )
        )
        # The week turned while HA was off (or the plan was never made).
        if not self._planned:

            @callback
            def _catch_up(_now: datetime) -> None:
                self._run_new_week()

            self._unsubs.append(async_call_later(self._hass, STARTUP_DELAY, _catch_up))

    @callback
    def _run_new_week(self) -> None:
        if self._planned:
            return
        self._entry.async_create_background_task(
            self._hass, self.async_plan(new_week=True), "food_planning weekly plan"
        )

    @callback
    def async_stop(self) -> None:
        """Stop the schedule (on unload)."""
        while self._unsubs:
            self._unsubs.pop()()

    @callback
    def async_add_event_listener(
        self, listener: Callable[[str, dict[str, Any]], None]
    ) -> CALLBACK_TYPE:
        """Call listener(event_type, data) when the week is planned or cooked."""
        self._event_listeners.append(listener)
        return lambda: self._event_listeners.remove(listener)

    @callback
    def fire(self, event_type: str, data: dict[str, Any]) -> None:
        """Tell the event entity."""
        for listener in list(self._event_listeners):
            listener(event_type, data)

    # Scoring

    def candidates(self, exclude: set[str]) -> list[Candidate]:
        """Dinner recipes not in exclude and not cooked lately, best first."""
        store = self._store
        data = self._entry.runtime_data
        lookup = data.offers
        min_discount = lookup.min_discount if lookup else 0
        now = dt_util.utcnow()
        # Same order all week, different next week.
        jitter = random.Random(store.week.week or self.week)
        result: list[Candidate] = []
        for recipe in store.recipes:
            if recipe.uid in exclude or not is_dinner(recipe):
                continue
            last = store.last_cooked(recipe.uid)
            last_dt = dt_util.parse_datetime(last) if last else None
            if last_dt and now - last_dt < timedelta(days=RECENT_DAYS):
                continue
            score = jitter.random() * 0.8
            if recipe.total_minutes and recipe.total_minutes <= QUICK_MINUTES:
                score += 1
            score += 0.5 if last_dt is None or now - last_dt > timedelta(days=45) else 0
            cand = Candidate(recipe, score, last_cooked=last_dt)
            if lookup is not None:
                seen: set[str] = set()
                bonus = 0.0
                for text in recipe.ingredients:
                    name = store.product_name(text)
                    if not name or name == ALWAYS_AVAILABLE or name in seen:
                        continue
                    seen.add(name)
                    if not (hits := lookup.offers_for(name)):
                        continue
                    hit = hits[0]
                    main = store.product_section(text)
                    if is_deal(hit, min_discount):
                        cand.deals.append((name, hit))
                        bonus += 2 if main in MAIN_SECTIONS else 0.7
                    else:
                        cand.offers.append((name, hit))
                        bonus += 0.2
                cand.score += min(bonus, 4)
            result.append(cand)
        result.sort(key=lambda c: c.score, reverse=True)
        return result

    def reason(self, cand: Candidate) -> str:
        """A short reason written in code, when the AI doesn't give one."""
        texts = self._texts()
        if cand.deals:
            name, hit = max(cand.deals, key=lambda d: d[1].discount_percent or 0)
            return texts["deal"].format(
                name=name.capitalize(), discount=format_discount(hit), chain=hit.chain
            )
        recipe = cand.recipe
        if recipe.total_minutes and recipe.total_minutes <= QUICK_MINUTES:
            return texts["quick"].format(minutes=recipe.total_minutes).capitalize()
        if cand.offers:
            name, hit = cand.offers[0]
            return texts["offer"].format(name=name.capitalize(), chain=hit.chain)
        if cand.last_cooked is None:
            return texts["never"].capitalize()
        return texts["long_ago"].capitalize()

    # Making the plan

    def _count(self) -> int:
        return int(self._entry.options.get(CONF_WEEKLY_COUNT, DEFAULT_WEEKLY_COUNT))

    async def async_plan(
        self, count: int | None = None, *, new_week: bool = False
    ) -> WeekPlan:
        """Make the plan again, keeping what the user chose.

        On a new week, last week's uncooked dinners stay when they're
        pinned or added by the user; the rest are replaced.
        """
        store = self._store
        count = count or self._count()
        plan = self._ensure_week()
        if new_week and plan.created is not None:
            return plan
        # One that has been shopped for is kept too: the food is bought.
        plan.dinners = [
            d for d in plan.dinners if d.pinned or d.added or d.cooked_at or d.shopped
        ]
        free = count - len([d for d in plan.dinners if d.cooked_at is None])
        picked = self._pick(plan, free) if free > 0 else []
        plan.dinners.extend(picked)
        self.last_added = len(picked)
        plan.created = dt_util.utcnow().isoformat()
        await store.async_save()
        self.fire(
            EVENT_PLANNED,
            {"week": plan.week, "dinners": [self.title(d) for d in plan.dinners]},
        )
        return plan

    def _main_product(self, recipe: Recipe) -> str | None:
        """The meat, fish or cheese the dish is built on, if any."""
        for wanted in (("meat", "fish"), ("deli", "cheese")):
            for text in recipe.ingredients:
                if self._store.product_section(text) in wanted:
                    return self._store.product_key(text)
        return None

    def _pick(self, plan: WeekPlan, count: int) -> list[WeekDinner]:
        """The best candidates that make a varied week."""
        exclude = {d.recipe_uid for d in plan.dinners if d.recipe_uid}
        cands = self.candidates(exclude | set(plan.removed))
        if len(cands) < count and plan.removed:
            # Too few left: better to suggest something removed earlier.
            uids = {c.recipe.uid for c in cands}
            extra = self.candidates(exclude | uids)[: count - len(cands)]
            cands += extra
            plan.removed = [
                uid for uid in plan.removed if uid not in {c.recipe.uid for c in extra}
            ]
        used = [
            self._main_product(recipe)
            for d in plan.dinners
            if d.cooked_at is None
            and (recipe := self._store.get_recipe(d.recipe_uid or ""))
        ]
        picked: list[WeekDinner] = []
        while cands and len(picked) < count:
            best = max(
                cands,
                key=lambda c: (
                    c.score
                    - (
                        REPEAT_PENALTY * used.count(main)
                        if (main := self._main_product(c.recipe))
                        else 0
                    )
                ),
            )
            cands.remove(best)
            used.append(self._main_product(best.recipe))
            picked.append(
                WeekDinner(recipe_uid=best.recipe.uid, reason=self.reason(best))
            )
        return picked

    # Changes made by the user

    def _dinner(self, recipe_uid: str) -> WeekDinner | None:
        return next(
            (
                d
                for d in self._store.week.dinners
                if d.recipe_uid == recipe_uid and d.cooked_at is None
            ),
            None,
        )

    def _ensure_week(self) -> WeekPlan:
        """This week's plan. A new week starts with what the user chose."""
        store = self._store
        if store.week.week != self.week:
            kept = [
                d
                for d in store.week.dinners
                if d.cooked_at is None
                and (d.pinned or d.added)
                and store.get_recipe(d.recipe_uid or "")
            ]
            for dinner in store.week.dinners:
                if dinner.cooked_at is None and not any(d is dinner for d in kept):
                    self._take_off_shopping(dinner)
            for dinner in kept:
                dinner.rolled_over = True
            store.week = WeekPlan(week=self.week, dinners=kept)
        return store.week

    def _take_off_shopping(self, dinner: WeekDinner) -> None:
        if dinner.recipe_uid:
            self._store.take_off_shopping(dinner.recipe_uid, dinner.shopped)
        dinner.shopped = []

    def add(self, recipe: Recipe) -> None:
        """Add a recipe the user picked. Kept until cooked."""
        plan = self._ensure_week()
        if recipe.uid in plan.removed:
            plan.removed.remove(recipe.uid)
        if (dinner := self._dinner(recipe.uid)) is not None:
            dinner.added = True
            return
        plan.dinners.append(WeekDinner(recipe_uid=recipe.uid, added=True))

    def remove(self, key: str) -> bool:
        """Take a dinner out; a recipe isn't suggested again this week.

        key is a recipe uid, or an idea's title.
        """
        plan = self._store.week
        before = len(plan.dinners)
        for dinner in plan.dinners:
            if dinner.cooked_at is None and key in (dinner.recipe_uid, dinner.title):
                self._take_off_shopping(dinner)
        plan.dinners = [
            d
            for d in plan.dinners
            if d.cooked_at is not None or key not in (d.recipe_uid, d.title)
        ]
        if self._store.get_recipe(key) and key not in plan.removed:
            plan.removed.append(key)
        return len(plan.dinners) != before

    def pin(self, recipe_uid: str, pinned: bool) -> bool:
        """Keep (or stop keeping) a dinner when the plan is made again."""
        if (dinner := self._dinner(recipe_uid)) is None:
            return False
        dinner.pinned = pinned
        return True

    def swap(self, key: str) -> WeekDinner | None:
        """Replace a dinner with the best other candidate, without the AI."""
        plan = self._store.week
        index = next(
            (
                i
                for i, d in enumerate(plan.dinners)
                if d.cooked_at is None and key in (d.recipe_uid, d.title)
            ),
            None,
        )
        if index is None:
            return None
        self._take_off_shopping(plan.dinners[index])
        if self._store.get_recipe(key) and key not in plan.removed:
            plan.removed.append(key)
        exclude = {d.recipe_uid for d in plan.dinners if d.recipe_uid}
        exclude.update(plan.removed)
        cands = self.candidates(exclude)
        if not cands:
            del plan.dinners[index]
            return None
        new = WeekDinner(recipe_uid=cands[0].recipe.uid, reason=self.reason(cands[0]))
        plan.dinners[index] = new
        return new

    # Reading the plan

    def title(self, dinner: WeekDinner) -> str:
        """The recipe's title, or the idea's."""
        if dinner.recipe_uid and (recipe := self._store.get_recipe(dinner.recipe_uid)):
            return recipe.title
        return dinner.title or ""

    def open_dinners(self) -> list[tuple[WeekDinner, Recipe]]:
        """This week's dinners with a saved recipe, not cooked yet."""
        if self._store.week.week != self.week:
            return []
        result = []
        for dinner in self._store.week.dinners:
            if (
                dinner.cooked_at is None
                and dinner.recipe_uid
                and (recipe := self._store.get_recipe(dinner.recipe_uid))
            ):
                result.append((dinner, recipe))
        return result

    def current(self) -> WeekPlan | None:
        """This week's plan, or None if it's from an earlier week or empty."""
        plan = self._store.week
        return plan if plan.week == self.week and plan.dinners else None

    def tonight(self) -> Recipe | None:
        """The best open dinner for today: quick on weekdays."""
        weekday = dt_util.now().weekday() < 4
        best: tuple[float, Recipe] | None = None
        for index, (_dinner, recipe) in enumerate(self.open_dinners()):
            score = -index * 0.01
            minutes = recipe.total_minutes or 45
            if weekday and minutes <= QUICK_MINUTES:
                score += 1
            if not weekday and minutes > QUICK_MINUTES:
                score += 0.5
            if best is None or score > best[0]:
                best = (score, recipe)
        return best[1] if best else None

    def _dinner_rows(self) -> dict[str, dict[str, Any]]:
        """The open dinners' ingredients by product, what is settled apart."""
        store = self._store
        by_hand = [
            parse(i.summary).name
            for i in store.open_items(SHOPPING)
            if not i.recipe_uids and not parse(i.summary).amounts
        ]
        rows: dict[str, dict[str, Any]] = {}
        for dinner, recipe in self.open_dinners():
            # Also what was added from the recipe itself.
            on_list = self._store.on_list_for(recipe)
            settled = {name_key(t): 0 for t in recipe.ingredients}
            for key in settled:
                bought = [name_key(t) for t in dinner.shopped].count(key)
                have = [name_key(t) for t in dinner.have].count(key)
                settled[key] = max(bought, on_list.count(key)) + have
            for text in recipe.ingredients:
                product = store.product_key(text)
                # Optional ones, water and salt share a name: a row each.
                optional = product == ALWAYS_AVAILABLE
                key = name_key(text) if optional else product
                row = rows.setdefault(
                    key,
                    {
                        "key": key,
                        "open": [],
                        "settled": [],
                        "recipes": [],
                        "optional": optional,
                        "staple": store.is_staple(text),
                        "section": store.product_section(text),
                    },
                )
                name = parse(text).name
                if settled[name_key(text)] > 0:
                    settled[name_key(text)] -= 1
                    row["settled"].append((dinner, recipe, text))
                elif any(same_product(name, other) for other in by_hand):
                    row["settled"].append((dinner, recipe, text))
                else:
                    row["open"].append((dinner, recipe, text))
                if recipe.title not in row["recipes"]:
                    row["recipes"].append(recipe.title)
        return rows

    def shopping_rows(self) -> list[dict[str, Any]]:
        """What the open dinners need, one row per product, to tick and buy.

        A row shows what isn't settled yet. One where everything is (on the
        list, bought, or at home) has "on_list" set and isn't preselected.
        """
        result = []
        for row in self._dinner_rows().values():
            texts = [t for _d, _r, t in row["open"] or row["settled"]]
            result.append(
                {
                    "key": row["key"],
                    "text": self._row_text(texts),
                    "texts": texts,
                    "recipes": row["recipes"],
                    "optional": row["optional"],
                    "staple": row["staple"],
                    "on_list": not row["open"],
                    "section": row["section"],
                }
            )
        order = list(SECTIONS)
        return sorted(
            result,
            key=lambda r: (
                order.index(r["section"]) if r["section"] in order else len(order)
            ),
        )

    @staticmethod
    def _row_text(texts: list[str]) -> str:
        """The amounts added up; different kinds of a product listed."""
        groups: list[list[str]] = []
        for text in texts:
            name = parse(text).name
            for group in groups:
                if same_product(parse(group[0]).name, name):
                    group.append(text)
                    break
            else:
                groups.append([text])
        return " + ".join(total(g) for g in groups)

    def to_buy(self) -> list[str]:
        """Ingredients of the open dinners to buy: no staples, not on the list."""
        return [
            row["text"]
            for row in self.shopping_rows()
            if not row["staple"] and not row["on_list"]
        ]

    def add_to_shopping(
        self, products: list[str] | None = None, *, merge: bool = True
    ) -> list[ShoppingItem]:
        """Put the chosen rows (default: those to buy) on the shopping list.

        The caller saves.
        """
        added: dict[str, ShoppingItem] = {}
        for row in self._dinner_rows().values():
            chosen = not row["staple"] if products is None else row["key"] in products
            if not chosen:
                # Unticked: they have it. Staples are never asked about.
                if products is not None and not row["staple"]:
                    for dinner, _recipe, text in row["open"]:
                        dinner.have.append(text)
                continue
            # A settled row that was ticked is wanted once more.
            again = not row["open"] and products is not None
            for dinner, recipe, text in row["settled"] if again else row["open"]:
                items = self._store.add_recipe_to_shopping(
                    recipe,
                    ingredients=[text],
                    merge=merge,
                    # One more than is on the list, unless it was ticked again.
                    times=1
                    if again
                    else 1 + self._store.on_list_for(recipe).count(name_key(text)),
                )
                added |= {item.uid: item for item in items}
                if text in dinner.have:
                    dinner.have.remove(text)
                if not again or text not in dinner.shopped:
                    dinner.shopped.append(text)
        return list(added.values())

    def as_json(self) -> dict[str, Any] | None:
        """The plan for the dashboards and actions."""
        plan = self.current()
        if plan is None:
            return None
        store = self._store
        lookup = self._entry.runtime_data.offers
        dinners = []
        for dinner in plan.dinners:
            recipe = store.get_recipe(dinner.recipe_uid or "")
            item: dict[str, Any] = {
                "recipe_uid": dinner.recipe_uid,
                "title": self.title(dinner),
                "reason": dinner.reason,
                "pinned": dinner.pinned,
                "added": dinner.added,
                "rolled_over": dinner.rolled_over,
                "cooked": dinner.cooked_at is not None,
                "cooked_at": dinner.cooked_at,
                "idea": recipe is None,
            }
            if recipe is not None:
                item["total_minutes"] = recipe.total_minutes
                if lookup is not None:
                    item["deals"] = [
                        {"product": name, **hit.as_json()}
                        for name, hit in self._deals(recipe)
                    ]
            dinners.append(item)
        return {
            "week": plan.week,
            "created": plan.created,
            "dinners": dinners,
            "left": len([d for d in dinners if not d["cooked"]]),
        }

    def _deals(self, recipe: Recipe) -> list[tuple[str, OfferHit]]:
        lookup = self._entry.runtime_data.offers
        if lookup is None:
            return []
        result = []
        seen: set[str] = set()
        for text in recipe.ingredients:
            name = self._store.product_name(text)
            if name and name != ALWAYS_AVAILABLE and name not in seen:
                seen.add(name)
                hits = lookup.offers_for(name)
                if hits and is_deal(hits[0], lookup.min_discount):
                    result.append((name, hits[0]))
        return result
