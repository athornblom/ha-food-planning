"""What every fetch from the internet has in common."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from aiohttp import ClientTimeout

FETCH_TIMEOUT = ClientTimeout(total=20)
MAX_REDIRECTS = 5
REDIRECTS = frozenset({301, 302, 303, 307, 308})
# Identify honestly. Sites that block automated clients are respected, not
# worked around; the user can paste the recipe text instead.
HEADERS = {
    "User-Agent": (
        "HomeAssistant food_planning (+https://github.com/athornblom/ha-food-planning)"
    ),
    "Accept-Language": "sv,en;q=0.8",
}


def is_public_url(url: str) -> bool:
    """False for links into the local network.

    Links and images come from outside, and could otherwise make Home
    Assistant fetch something from the home network and publish it.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower().rstrip(".")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." in host and not host.endswith(
            (".local", ".lan", ".home", ".internal", ".localdomain", ".home.arpa")
        )
    return address.is_global
