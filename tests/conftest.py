"""Test setup.

The integration's __init__ pulls in the web server and frontend. These tests
only need its modules, so the packages are registered without running it.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

ROOT = Path(__file__).parent.parent / "custom_components" / "food_planning"
for _name, _path in (("fp", ROOT), ("fp.offers", ROOT / "offers")):
    _package = ModuleType(_name)
    _package.__path__ = [str(_path)]
    sys.modules[_name] = _package

from fp import store as store_module, suggestions  # noqa: E402


class FakeStorage:
    """Stands in for Home Assistant's Store: keeps what's saved."""

    def __init__(self, *_args, **_kwargs):
        self.data = None
        self.saves = 0

    async def async_load(self):
        return json.loads(
            (Path(__file__).parent / "fixtures/storage_v1.json").read_text()
        )

    async def async_save(self, data):
        self.saves += 1
        self.data = json.loads(json.dumps(data))


class FakeServices:
    """Answers ai_task.generate_data. Answers are dicts or exceptions."""

    def __init__(self):
        self.calls = []
        self.answers = []

    async def async_call(self, domain, service, data, **_kwargs):
        self.calls.append(data)
        answer = self.answers.pop(0) if self.answers else {}
        if isinstance(answer, Exception):
            raise answer
        return {"data": answer}


@pytest.fixture
def hass():
    return SimpleNamespace(data={}, services=FakeServices())


@pytest.fixture
def store(monkeypatch):
    """An empty store with the Swedish default categories."""
    monkeypatch.setattr(store_module, "Store", FakeStorage)
    result = store_module.FoodPlanningStore(None)
    result.categories = list(store_module.DEFAULT_CATEGORIES["sv"])
    return result


@pytest.fixture
def entry(store):
    tasks = []
    return SimpleNamespace(
        options={},
        runtime_data=SimpleNamespace(store=store, offers=None),
        tasks=tasks,
        async_create_background_task=lambda _hass, coro, _name: (
            tasks.append(coro),
            coro.close(),
        ),
    )


@pytest.fixture
def clock(monkeypatch):
    """Sets the time: clock(2026, 11, 23, 6). Local time is UTC."""

    def set_time(*args):
        now = datetime(*args, tzinfo=UTC)
        for name in ("now", "utcnow"):
            monkeypatch.setattr(suggestions.dt_util, name, lambda: now)
        monkeypatch.setattr(suggestions.dt_util, "as_local", lambda value: value)

    set_time(2026, 11, 24, 12)
    return set_time


@pytest.fixture
def planner(hass, entry, clock):
    return suggestions.Suggestions(hass, entry)
