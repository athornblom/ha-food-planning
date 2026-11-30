"""Suggestions for the week's dinners, from saved recipes.

Recipes are scored in code (quick, not cooked lately, on offer when the
offers module is on), and the best ones that make a varied week are picked,
with a short reason for each. No AI is involved, and nothing needs looking
after: shopping for one is choosing it, the rest are replaced next week.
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
from .domain.models import ALWAYS_AVAILABLE, Meal, Recipe, Suggestion, WeekPlan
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


class Suggestions:
    """Makes and changes the week's suggestions."""

    def __init__(self, hass: HomeAssistant, entry: FoodPlanningConfigEntry) -> None:
        """Initialize."""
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

        @callback
        def _midnight(_now: datetime) -> None:
            # Bought meals nobody marked as cooked go away by themselves.
            if self._store.refresh(dt_util.now()):
                self._entry.async_create_background_task(
                    self._hass, self._store.async_save(), "food_planning meals"
                )

        self._unsubs.append(
            async_track_time_change(self._hass, _midnight, hour=0, minute=0, second=10)
        )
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
            if store.meal_for(recipe.uid) is not None:
                continue
            last = store.last_eaten(recipe.uid)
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
        """Make new suggestions, other ones than now if there are enough."""
        store = self._store
        count = count or self._count()
        plan = self._ensure_week()
        if new_week and plan.created is not None:
            return plan
        shown = {d.recipe_uid for d in plan.dinners}
        plan.dinners = self._pick(plan, count, shown)
        self.last_added = len(plan.dinners)
        plan.created = dt_util.utcnow().isoformat()
        await store.async_save()
        self.fire(
            EVENT_PLANNED,
            {"week": plan.week, "dinners": [r.title for _, r in self.suggestions()]},
        )
        return plan

    def _ensure_week(self) -> WeekPlan:
        """This week's plan."""
        if self._store.week.week != self.week:
            self._store.week = WeekPlan(week=self.week)
        return self._store.week

    def _main_product(self, recipe: Recipe) -> str | None:
        """The meat, fish or cheese the dish is built on, if any."""
        for wanted in (("meat", "fish"), ("deli", "cheese")):
            for text in recipe.ingredients:
                if self._store.product_section(text) in wanted:
                    return self._store.product_key(text)
        return None

    def _pick(self, plan: WeekPlan, count: int, shown: set[str]) -> list[Suggestion]:
        """The best candidates that make a varied week.

        When there are too few, what was shown or removed is used again.
        """
        all_cands = self.candidates(set())
        groups = [
            [c for c in all_cands if c.recipe.uid not in shown | set(plan.removed)],
            [c for c in all_cands if c.recipe.uid in shown - set(plan.removed)],
            [c for c in all_cands if c.recipe.uid in plan.removed],
        ]
        # What is bought or on the list is part of the week too.
        used = [
            self._main_product(r)
            for _, r in self._store.ready_meals() + self._store.meals_on_list()
        ]
        picked: list[Suggestion] = []
        for cands in groups:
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
                picked.append(Suggestion(best.recipe.uid, self.reason(best)))
        return picked

    # Changes made by the user

    def remove(self, recipe_uid: str) -> bool:
        """Take a suggestion away; it isn't suggested again this week."""
        plan = self._store.week
        before = len(plan.dinners)
        plan.dinners = [d for d in plan.dinners if d.recipe_uid != recipe_uid]
        if len(plan.dinners) == before:
            return False
        plan.removed.append(recipe_uid)
        return True

    def swap(self, recipe_uid: str) -> Suggestion | None:
        """Replace a suggestion with the best other one."""
        plan = self._store.week
        index = next(
            (i for i, d in enumerate(plan.dinners) if d.recipe_uid == recipe_uid), None
        )
        if index is None:
            return None
        plan.removed.append(recipe_uid)
        exclude = {d.recipe_uid for d in plan.dinners} | set(plan.removed)
        if not (cands := self.candidates(exclude)):
            del plan.dinners[index]
            return None
        new = Suggestion(cands[0].recipe.uid, self.reason(cands[0]))
        plan.dinners[index] = new
        return new

    # Reading

    def suggestions(self) -> list[tuple[Suggestion, Recipe]]:
        """This week's suggestions that aren't shopped for or eaten."""
        store = self._store
        if not self.enabled or store.week.week != self.week:
            return []
        return [
            (suggestion, recipe)
            for suggestion in store.week.dinners
            if (recipe := store.get_recipe(suggestion.recipe_uid))
            and store.meal_for(recipe.uid) is None
            and not self._recently(recipe)
        ]

    def _recently(self, recipe: Recipe) -> bool:
        last = self._store.last_eaten(recipe.uid)
        when = dt_util.parse_datetime(last) if last else None
        return bool(when and dt_util.utcnow() - when < timedelta(days=RECENT_DAYS))

    def tonight(self) -> Recipe | None:
        """What to cook today, of what's bought: quick on weekdays, else oldest."""
        ready = [recipe for _meal, recipe in self._store.ready_meals()]
        if dt_util.now().weekday() < 4:
            quick = [r for r in ready if (r.total_minutes or 45) <= QUICK_MINUTES]
            ready = quick or ready
        return ready[0] if ready else None

    def as_json(self) -> dict[str, Any]:
        """Meals and suggestions, for the dashboard and actions."""
        store = self._store

        def meal_json(meal: Meal, recipe: Recipe) -> dict[str, Any]:
            bought, count = store.progress(meal)
            return {
                "recipe_uid": recipe.uid,
                "title": recipe.title,
                "total_minutes": recipe.total_minutes,
                "bought": bought,
                "count": count,
                "ready_at": meal.ready_at,
            }

        return {
            "week": self.week,
            "ready": [meal_json(m, r) for m, r in store.ready_meals()],
            "on_list": [meal_json(m, r) for m, r in store.meals_on_list()],
            "suggestions": [
                {
                    "recipe_uid": recipe.uid,
                    "title": recipe.title,
                    "total_minutes": recipe.total_minutes,
                    "reason": suggestion.reason,
                    "deals": [
                        {"product": name, **hit.as_json()}
                        for name, hit in self._deals(recipe)
                    ],
                }
                for suggestion, recipe in self.suggestions()
            ],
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
