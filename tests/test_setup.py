"""Starts a real Home Assistant with the integration, and talks to it."""

from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path
import shutil
import socket
import sys
from unittest.mock import patch

import aiohttp
import pytest

from homeassistant.helpers import entity_registry as er

ROOT = Path(__file__).parent.parent
FIXTURE = Path(__file__).parent / "fixtures/storage_v1.json"


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Client:
    """A websocket connection, as a dashboard has."""

    def __init__(self, socket_):
        self._socket = socket_
        self._id = 0

    async def send(self, **message):
        self._id += 1
        await self._socket.send_json({"id": self._id, **message})
        return self._id

    async def receive(self, kind, message_id):
        async with asyncio.timeout(15):
            while True:
                message = await self._socket.receive_json()
                if message["id"] == message_id and message["type"] == kind:
                    return message

    async def call(self, **message):
        return await self.receive("result", await self.send(**message))

    async def subscribe(self, type_):
        """The first data a subscription sends."""
        message_id = await self.send(type=type_)
        return (await self.receive("event", message_id))["event"]


@contextlib.asynccontextmanager
async def running(config: Path):
    """Home Assistant with the integration set up, and a client."""

    from homeassistant import bootstrap, loader
    from homeassistant.auth.const import GROUP_ID_ADMIN
    from homeassistant.core import SupportsResponse
    from homeassistant.helpers import aiohttp_client  # noqa: F401
    from homeassistant.runner import RuntimeConfig

    port = _free_port()
    (config / ".storage").mkdir()
    shutil.copytree(
        ROOT / "custom_components",
        config / "custom_components",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (config / ".storage/food_planning").write_text(
        json.dumps(
            {
                "version": 1,
                "minor_version": 1,
                "key": "food_planning",
                "data": json.loads(FIXTURE.read_text()),
            }
        )
    )
    (config / "configuration.yaml").write_text(
        f"http:\n  server_host: 127.0.0.1\n  server_port: {port}\nfrontend:\n"
    )
    for name in [n for n in sys.modules if n.startswith("custom_components")]:
        del sys.modules[name]
    # Can only be turned on once per process.
    with patch("homeassistant.block_async_io.enable"):
        hass = await bootstrap.async_setup_hass(
            RuntimeConfig(config_dir=str(config), skip_pip=False)
        )
    assert hass is not None
    assert loader.DATA_CUSTOM_COMPONENTS in hass.data
    try:
        await hass.async_start()

        prompts, answers = [], {}

        async def generate_data(call):
            prompts.append(call.data["task_name"])
            return {"data": answers.pop(call.data["task_name"], {})}

        hass.services.async_register(
            "ai_task",
            "generate_data",
            generate_data,
            supports_response=SupportsResponse.ONLY,
        )
        hass.prompts, hass.answers = prompts, answers
        hass.base = f"http://127.0.0.1:{port}"
        flow = await hass.config_entries.flow.async_init(
            "food_planning", context={"source": "user"}
        )
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"language": "Swedish"}
        )
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        user = await hass.auth.async_create_system_user(
            "test", group_ids=[GROUP_ID_ADMIN]
        )
        token = hass.auth.async_create_access_token(
            await hass.auth.async_create_refresh_token(user)
        )
        async with (
            aiohttp.ClientSession() as session,
            session.ws_connect(f"http://127.0.0.1:{port}/api/websocket") as ws,
        ):
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            assert (await ws.receive_json())["type"] == "auth_ok"
            yield hass, Client(ws)
    finally:
        await hass.async_stop(force=True)


def run(tmp_path, scenario):
    async def main():
        async with running(tmp_path) as (hass, client):
            await scenario(hass, client)

    asyncio.run(main())


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_set_up_use_reload_and_unload(tmp_path):
    async def scenario(hass, client):
        entry = hass.config_entries.async_entries("food_planning")[0]
        assert entry.state.value == "loaded"
        for entity_id in (
            "todo.food_planning_shopping_list",
            "sensor.food_planning_recipes",
            "sensor.food_planning_week_to_buy",
            "sensor.food_planning_dinner_tonight",
            "event.food_planning_timer",
        ):
            assert hass.states.get(entity_id) is not None, entity_id
        assert hass.states.get("sensor.food_planning_recipes").state == "2"

        # At home is gone, but its items are kept.
        assert hass.states.get("todo.food_planning_pantry") is None
        assert not hass.services.has_service("food_planning", "move_bought_to_pantry")
        backup = json.loads(
            (tmp_path / ".storage/food_planning.pantry_backup").read_text()
        )
        assert [
            [i["summary"] for i in s["items"]] for s in backup["data"]["snapshots"]
        ] == [["Ris"]]

        data = await client.subscribe("food_planning/recipes/subscribe")
        assert [r["title"] for r in data["recipes"]] == ["Köttfärssås", "Kladdkaka"]

        # The browser gets every file, under a path with the version.
        version = json.loads(
            (ROOT / "custom_components/food_planning/manifest.json").read_text()
        )["version"]
        for file in (ROOT / "custom_components/food_planning/frontend").glob("*.js"):
            url = f"{hass.base}/food_planning/frontend/{version}/{file.name}"
            async with aiohttp.ClientSession() as session, session.get(url) as resp:
                assert resp.status == 200, url
                assert "javascript" in resp.content_type

        await hass.services.async_call(
            "todo",
            "add_item",
            {"entity_id": "todo.food_planning_shopping_list", "item": "Bröd"},
            blocking=True,
        )
        assert hass.states.get("todo.food_planning_shopping_list").state == "3"

        # What 0.16 had put on the list is a meal now.
        assert data["kitchen"]["on_list"][0]["title"] == "Köttfärssås"

        def tonight():
            return hass.states.get("sensor.food_planning_dinner_tonight").state

        # Shop for it: "have this already?", untick one, always have one.
        async def rows():
            result = await client.call(type="food_planning/meals/rows", recipes=["r1"])
            return {r["key"]: r for r in result["result"]["rows"]}

        before = await rows()
        assert list(before) == [
            "köttfärs",
            "1 gul lök",
            "400 g krossade tomater",
            "salt",
        ]
        assert before["salt"]["staple"]
        result = await client.call(
            type="food_planning/staples/set", product="1 gul lök", staple=True
        )
        assert result["success"]
        assert (await rows())["1 gul lök"]["staple"]
        result = await client.call(
            type="food_planning/meals/shop",
            recipes=["r1"],
            products=["köttfärs", "400 g krossade tomater"],
        )
        assert result["result"] == {"added": 2}
        assert hass.states.get("sensor.food_planning_week_to_buy").state == "2"
        assert tonight() == "unknown"

        # Tick it off, as in the app or by voice: it's bought.
        for item in ("500 g köttfärs", "400 g krossade tomater"):
            await hass.services.async_call(
                "todo",
                "update_item",
                {
                    "entity_id": "todo.food_planning_shopping_list",
                    "item": item,
                    "status": "completed",
                },
                blocking=True,
            )
        assert hass.states.get("sensor.food_planning_weekly_dinners").state == "1"
        assert tonight() == "Köttfärssås"
        # Klar med handlingen.
        result = await client.call(type="food_planning/shopping/finish")
        assert result["result"] == {"ready": ["Köttfärssås"]}
        # Mjölk and Bröd, which weren't ticked off, stay.
        assert hass.states.get("todo.food_planning_shopping_list").state == "2"
        assert tonight() == "Köttfärssås"

        # Cooked, and undone.
        for undo, expected in ((False, "unknown"), (True, "Köttfärssås")):
            result = await client.call(
                type="food_planning/recipes/cooked", uid="r1", undo=undo
            )
            assert result["success"]
            assert tonight() == expected

        # Bought is bought after a restart too.
        assert await hass.config_entries.async_reload(entry.entry_id)
        assert tonight() == "Köttfärssås"
        result = await client.call(type="food_planning/meals/remove", uid="r1")
        assert result["success"]
        assert tonight() == "unknown"
        result = await client.call(
            type="food_planning/suggestions/update", action="plan"
        )
        assert result["result"] == {"added": 1}
        for service in ("add_to_week", "remove_from_week"):
            assert not hass.services.has_service("food_planning", service)

        assert await hass.config_entries.async_reload(entry.entry_id)
        assert hass.states.get("sensor.food_planning_recipes").state == "2"
        assert await hass.config_entries.async_unload(entry.entry_id)

    run(tmp_path, scenario)


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_import_and_shop_with_one_ai_call(tmp_path):
    async def scenario(hass, client):
        await asyncio.sleep(1.5)  # the first naming of the old data
        hass.prompts.clear()
        hass.answers["Food Planning recipe import"] = {
            "is_recipe": True,
            "title": "Tacos",
            "ingredients": ["500 g köttfärs", "2 finhackade lökar", "salt"],
            "products": ["köttfärs | meat", "gul lök | fruit_veg", "- | spices"],
            "steps": ["Stek."],
            "categories": ["Middag"],
            "total_minutes": "25 min",
        }
        result = await client.call(
            type="call_service",
            domain="food_planning",
            service="import_recipe",
            service_data={"text": "Tacos ...", "add_to_shopping_list": True},
            return_response=True,
        )
        assert result["success"], result
        assert result["result"]["response"]["total_minutes"] == 25

        async def items():
            result = await client.call(
                type="todo/item/list", entity_id="todo.food_planning_shopping_list"
            )
            return [i["summary"] for i in result["result"]["items"]]

        # Added up with what was there, sorted by section, salt left out.
        await asyncio.sleep(2.5)
        assert await items() == ["2 finhackade lökar", "1 kg köttfärs", "Mjölk"]
        # Adding it again changes nothing.
        await hass.services.async_call(
            "food_planning",
            "add_recipe_to_shopping_list",
            {"recipe": "Tacos"},
            blocking=True,
        )
        assert await items() == ["2 finhackade lökar", "1 kg köttfärs", "Mjölk"]
        # Known products by voice, planning, shopping and cooking: no AI.
        for item in ("Mjölk", "2 lökar"):
            await hass.services.async_call(
                "todo",
                "add_item",
                {"entity_id": "todo.food_planning_shopping_list", "item": item},
                blocking=True,
            )
        for service in ("plan_week", "add_week_to_shopping_list"):
            await hass.services.async_call("food_planning", service, {}, blocking=True)
        await hass.services.async_call(
            "food_planning", "mark_cooked", {"recipe": "Tacos"}, blocking=True
        )
        await asyncio.sleep(2)
        assert "Mjölk" in await items()
        assert (await items()).count("Mjölk") == 1
        assert hass.prompts.count("Food Planning recipe import") == 1
        assert not [
            p for p in hass.prompts if p.endswith(("merge", "dinners", "update"))
        ]

    run(tmp_path, scenario)


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_ai_entity_can_be_cleared(tmp_path):
    async def scenario(hass, client):
        entry = hass.config_entries.async_entries("food_planning")[0]
        hass.config_entries.async_update_entry(
            entry,
            options={
                **entry.options,
                "ai_task_entity": "ai_task.old",
                "update_pantry": True,
                "weekly_new_ideas": True,
            },
        )
        # A sensor left from a store that isn't selected any more.
        registry = er.async_get(hass)
        for key in ("offers_gone", "flyer_valid_until_gone"):
            registry.async_get_or_create(
                "sensor",
                "food_planning",
                f"{entry.entry_id}_{key}",
                config_entry=entry,
            )
        await hass.async_block_till_done()
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        assert flow["type"] == "form", flow
        result = await hass.config_entries.options.async_configure(
            flow["flow_id"],
            {
                "language": "Swedish",
                "merge_shopping": True,
                "sort_shopping": True,
                "admin_only": False,
                "weekly": {"weekly_count": 4},
                "offers_section": {"offers": False},
            },
        )
        assert result["type"] == "create_entry", result
        await hass.async_block_till_done()
        assert "ai_task_entity" not in entry.options
        assert entry.options["weekly_count"] == 4
        for key in ("offers_gone", "flyer_valid_until_gone"):
            assert not registry.async_get_entity_id(
                "sensor", "food_planning", f"{entry.entry_id}_{key}"
            )
        assert entry.state.value == "loaded"

    run(tmp_path, scenario)


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_offers_follow_the_list(tmp_path):
    async def scenario(hass, client):
        from custom_components.food_planning.offers.coordinator import (
            OffersCoordinator,
            OffersData,
            StoreInfo,
        )
        from custom_components.food_planning.offers.models import Offer

        entry = hass.config_entries.async_entries("food_planning")[0]
        coordinator = OffersCoordinator(hass, entry)
        coordinator.store_ids = ["s"]
        headings = ["KÖTTFÄRS", "SKIVAT SMÖRGÅSPÅLÄGG", "BRÖD"]
        coordinator.data = OffersData(
            stores={"s": StoreInfo("s", "ICA", "ICA")},
            offers=[
                Offer(str(n), "s", h, "", 10, 1, "", "") for n, h in enumerate(headings)
            ],
        )
        entry.runtime_data.store.names |= {"2 ägg": "ägg", "bröd": "bröd"}
        entry.runtime_data.offers = coordinator
        coordinator._rebuild_index()
        coordinator.async_start = lambda: None
        unsub = entry.runtime_data.store.async_add_listener(
            coordinator._on_store_changed
        )

        message_id = await client.send(type="food_planning/offers/subscribe")
        event = (await client.receive("event", message_id))["event"]

        def why(event):
            return {o["heading"]: (o["on_list"], o["for"]) for o in event["offers"]}

        assert event["enabled"]
        assert why(event) == {
            "KÖTTFÄRS": (True, ["Köttfärssås"]),
            "SKIVAT SMÖRGÅSPÅLÄGG": (False, []),
            "BRÖD": (False, []),
        }
        # It's sent again when the list changes.
        await hass.services.async_call(
            "todo",
            "add_item",
            {"entity_id": "todo.food_planning_shopping_list", "item": "Bröd"},
            blocking=True,
        )
        event = (await client.receive("event", message_id))["event"]
        assert why(event)["BRÖD"] == (True, [])

        # Also when it's ticked off, which changes no product names.
        await hass.services.async_call(
            "todo",
            "update_item",
            {
                "entity_id": "todo.food_planning_shopping_list",
                "item": "500 g köttfärs",
                "status": "completed",
            },
            blocking=True,
        )
        event = (await client.receive("event", message_id))["event"]
        assert why(event)["KÖTTFÄRS"][0] is False

        items = await client.subscribe("food_planning/offers/items/subscribe")
        assert items["merging"] is True
        assert "bröd" in items["items"]
        unsub()

    run(tmp_path, scenario)
