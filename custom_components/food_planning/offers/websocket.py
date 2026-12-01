"""Websocket API for the Erbjudanden view: every current offer at the stores."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from ..const import DOMAIN, SIGNAL_OFFERS_UPDATED, SIGNAL_RECIPES_UPDATED
from ..data import loaded_entry
from ..domain.models import SHOPPING
from .coordinator import OffersCoordinator
from .services import offer_json


def _coordinator(hass: HomeAssistant) -> OffersCoordinator | None:
    entry = loaded_entry(hass)
    offers = entry.runtime_data.offers if entry else None
    return offers if isinstance(offers, OffersCoordinator) else None


def reasons(
    coordinator: OffersCoordinator,
) -> Callable[[list[str]], dict[str, Any]]:
    """Why an offer on these products concerns the household, if it does."""
    data = coordinator.config_entry.runtime_data
    store = data.store
    on_list = {store.product_name(i.summary) for i in store.open_items(SHOPPING)}
    in_recipes = {store.product_name(t) for r in store.recipes for t in r.ingredients}
    dinners: dict[str, list[str]] = {}
    for _, recipe in store.meals_on_list() + data.planner.suggestions():
        for name in {store.product_name(t) for t in recipe.ingredients}:
            if name:
                dinners.setdefault(name, []).append(recipe.title)

    def why(products: list[str]) -> dict[str, Any]:
        titles = [title for p in products for title in dinners.get(p, [])]
        return {
            "on_list": any(p in on_list for p in products),
            "for": list(dict.fromkeys(titles)),
            "in_recipes": any(p in in_recipes for p in products),
        }

    return why


@callback
def async_setup_offer_websocket(hass: HomeAssistant) -> None:
    """Register the offers websocket command."""
    websocket_api.async_register_command(hass, ws_subscribe_offers)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/offers/subscribe"})
@callback
def ws_subscribe_offers(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send all current offers now and after every fetch.

    Each offer says why it concerns the household, if it does: "on_list",
    "for" (recipes being shopped for or suggested) and "in_recipes".
    """

    last: list[Any] = [None]

    @callback
    def send() -> None:
        coordinator = _coordinator(hass)
        payload: dict[str, Any] = {"enabled": False, "stores": [], "offers": []}
        if coordinator is not None and coordinator.data is not None:
            data = coordinator.data
            why = reasons(coordinator)
            payload = {
                "enabled": True,
                "min_discount": coordinator.min_discount,
                "fetched_at": data.fetched_at,
                "stores": [
                    {
                        "id": info.id,
                        "title": info.title,
                        "chain": info.chain,
                        "valid_until": info.valid_until,
                        "ok": info.ok,
                    }
                    for info in data.stores.values()
                ],
                "offers": [
                    offer_json(coordinator, offer, info)
                    | {"id": offer.id, "store_id": offer.store_id}
                    | why(coordinator.product_names(offer))
                    for offer in data.current()
                    if (info := data.stores.get(offer.store_id)) is not None
                ],
            }
        if payload != last[0]:
            last[0] = payload
            connection.send_message(websocket_api.event_message(msg["id"], payload))

    unsubs = [
        async_dispatcher_connect(hass, signal, send)
        for signal in (SIGNAL_OFFERS_UPDATED, SIGNAL_RECIPES_UPDATED)
    ]

    @callback
    def unsubscribe() -> None:
        for unsub in unsubs:
            unsub()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])
    send()
