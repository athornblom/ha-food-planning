"""Recognizing links to the same page."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse

# Query parameters that only track where a link was shared from.
_TRACKING_PARAMS = frozenset(
    {"fbclid", "gclid", "igshid", "si", "mc_cid", "mc_eid", "ref", "share"}
)


def url_key(url: str) -> str:
    """A link without what doesn't change the page, to spot repeat imports.

    Drops the scheme, "www.", a trailing slash, the fragment and tracking
    parameters (TikTok links: every parameter).
    """
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host == "tiktok.com" or host.endswith(".tiktok.com"):
        query = ""
    else:
        query = urlencode(
            [
                (k, v)
                for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                if k.lower() not in _TRACKING_PARAMS
                and not k.lower().startswith("utm_")
            ]
        )
    return f"{host}{parsed.path.rstrip('/')}" + (f"?{query}" if query else "")
