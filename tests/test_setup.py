"""Starts a real Home Assistant with the integration, and talks to it."""

from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path
import shutil
import socket
import sys

import pytest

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
    import aiohttp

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
    hass = await bootstrap.async_setup_hass(
        RuntimeConfig(config_dir=str(config), skip_pip=False)
    )
    assert hass is not None
    assert loader.DATA_CUSTOM_COMPONENTS in hass.data
    try:
        await hass.async_start()

        prompts = []

        async def generate_data(call):
            prompts.append(call.data["task_name"])
            return {"data": {}}

        hass.services.async_register(
            "ai_task",
            "generate_data",
            generate_data,
            supports_response=SupportsResponse.ONLY,
        )
        hass.prompts = prompts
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

        await hass.services.async_call(
            "todo",
            "add_item",
            {"entity_id": "todo.food_planning_shopping_list", "item": "Bröd"},
            blocking=True,
        )
        assert hass.states.get("todo.food_planning_shopping_list").state == "3"

        result = await client.call(
            type="food_planning/week/update", action="add", uid="r1"
        )
        assert result["success"]
        assert hass.states.get("sensor.food_planning_dinner_tonight").state == (
            "Köttfärssås"
        )

        # "Have this already?": untick one, mark one as always at home.
        async def rows():
            result = await client.call(type="food_planning/week/shopping")
            return {r["key"]: r for r in result["result"]["rows"]}

        before = await rows()
        assert list(before) == [
            "köttfärs",
            "1 gul lök",
            "400 g krossade tomater",
            "salt",
        ]
        assert before["köttfärs"]["on_list"]
        assert before["salt"]["staple"]
        result = await client.call(
            type="food_planning/staples/set", product="1 gul lök", staple=True
        )
        assert result["success"]
        assert (await rows())["1 gul lök"]["staple"]
        assert hass.states.get("sensor.food_planning_week_to_buy").state == "1"
        result = await client.call(
            type="food_planning/week/update",
            action="shop",
            products=["400 g krossade tomater"],
        )
        assert result["result"] == {"added": 1}
        assert (await rows())["400 g krossade tomater"]["on_list"]

        result = await client.call(type="food_planning/recipes/cooked", uid="r1")
        assert result["success"]
        assert hass.states.get("sensor.food_planning_last_cooked").attributes[
            "title"
        ] == ("Köttfärssås")

        result = await client.call(
            type="food_planning/recipes/cooked", uid="r1", undo=True
        )
        assert result["success"]
        assert (
            hass.states.get("sensor.food_planning_dinner_tonight").state
            == "Köttfärssås"
        )

        assert await hass.config_entries.async_reload(entry.entry_id)
        assert hass.states.get("sensor.food_planning_recipes").state == "2"
        assert await hass.config_entries.async_unload(entry.entry_id)

    run(tmp_path, scenario)
