"""Fetch a recipe page or a TikTok video, and find the recipe's text."""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import json
import logging
import re
from typing import Any
from urllib.parse import urljoin, urlparse

from aiohttp import ClientError, ClientResponse, ClientResponseError

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..errors import error
from .net import FETCH_TIMEOUT, HEADERS, MAX_REDIRECTS, REDIRECTS, is_public_url

_LOGGER = logging.getLogger(__name__)


# Pages larger than this are cut off before parsing (a recipe page is far
# smaller; this guards against a link to a huge file).
MAX_PAGE_BYTES = 5_000_000


# Responses that mean the site refuses automated clients.
_REFUSED_STATUSES = frozenset({401, 402, 403, 429, 451})


TIKTOK_OEMBED_URL = "https://www.tiktok.com/oembed"


_SKIP_TAGS = frozenset(
    {"script", "style", "noscript", "svg", "nav", "header", "footer", "form"}
)


_BLOCK_TAGS = frozenset(
    {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section"}
)


@dataclass
class RecipeSource:
    """Text to extract a recipe from, plus where it came from."""

    text: str
    url: str | None = None
    image_url: str | None = None


def is_tiktok(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == "tiktok.com" or host.endswith(".tiktok.com")


class _PageParser(HTMLParser):
    """Collect JSON-LD blocks, og:image and visible text from a page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.jsonld: list[str] = []
        self.image_url: str | None = None
        self._text: list[str] = []
        self._skip_depth = 0
        self._in_jsonld = False
        self._jsonld_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "script" and attributes.get("type") == "application/ld+json":
            self._in_jsonld = True
            self._jsonld_buf = []
            return
        if tag == "meta" and self.image_url is None:
            prop = attributes.get("property") or attributes.get("name")
            if prop in ("og:image", "twitter:image") and attributes.get("content"):
                self.image_url = attributes["content"]
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self._text.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._in_jsonld and tag == "script":
            self._in_jsonld = False
            self.jsonld.append("".join(self._jsonld_buf))
            return
        if tag in _SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BLOCK_TAGS:
            self._text.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_jsonld:
            self._jsonld_buf.append(data)
        elif not self._skip_depth:
            self._text.append(data)

    @property
    def text(self) -> str:
        lines = (" ".join(line.split()) for line in "".join(self._text).splitlines())
        return "\n".join(line for line in lines if line)


# The parts of a schema.org Recipe worth sending to the AI: not reviews,
# ratings, nutrition, videos and the like, which can be most of it.
_RECIPE_KEYS = frozenset(
    {
        "name",
        "description",
        "recipeYield",
        "yield",
        "recipeIngredient",
        "ingredients",
        "recipeInstructions",
        "totalTime",
        "prepTime",
        "cookTime",
        "recipeCategory",
        "recipeCuisine",
        "keywords",
    }
)


_NOISE_KEYS = frozenset({"@id", "image", "url", "video", "thumbnailUrl"})


def _without_noise(node: Any) -> Any:
    if isinstance(node, list):
        return [_without_noise(child) for child in node]
    if isinstance(node, dict):
        return {k: _without_noise(v) for k, v in node.items() if k not in _NOISE_KEYS}
    return node


def _essential(recipe: dict[str, Any]) -> dict[str, Any]:
    return _without_noise({k: v for k, v in recipe.items() if k in _RECIPE_KEYS})


def _find_recipe_node(node: Any) -> dict[str, Any] | None:
    """Find a schema.org Recipe object in parsed JSON-LD."""
    if isinstance(node, list):
        for child in node:
            if found := _find_recipe_node(child):
                return found
    elif isinstance(node, dict):
        types = node.get("@type")
        if "Recipe" in (types if isinstance(types, list) else [types]):
            return node
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node and (found := _find_recipe_node(node[key])):
                return found
    return None


def _parse_page(html: str, url: str, base_url: str | None = None) -> RecipeSource:
    """Turn a page into recipe text. Runs in the executor.

    Image links are resolved against base_url (the page's address after
    redirects), since pages often use relative ones.
    """
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    base = base_url or url

    def absolute(image: str | None) -> str | None:
        return urljoin(base, image) if image else None

    for block in parser.jsonld:
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        if recipe := _find_recipe_node(data):
            image = recipe.get("image")
            if isinstance(image, list):
                image = image[0] if image else None
            if isinstance(image, dict):
                image = image.get("url")
            return RecipeSource(
                text=json.dumps(_essential(recipe), ensure_ascii=False),
                url=url,
                image_url=absolute(
                    image if isinstance(image, str) else parser.image_url
                ),
            )

    return RecipeSource(text=parser.text, url=url, image_url=absolute(parser.image_url))


_TIKTOK_DATA_RE = re.compile(
    r'<script[^>]+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>',
    re.DOTALL,
)


def _parse_tiktok_page(html: str, url: str) -> RecipeSource | None:
    """Read the caption from the data TikTok embeds in a video page.

    Runs in the executor. Returns None if the page has no caption data.
    """
    match = _TIKTOK_DATA_RE.search(html)
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
        item = data["__DEFAULT_SCOPE__"]["webapp.video-detail"]["itemInfo"][
            "itemStruct"
        ]
    except (ValueError, KeyError, TypeError):
        return None
    caption = (item.get("desc") or "").strip()
    if not caption:
        return None
    author = (item.get("author") or {}).get("nickname")
    cover = (item.get("video") or {}).get("cover")
    text = f"TikTok video by {author}\n\n{caption}" if author else caption
    return RecipeSource(
        text=text, url=url, image_url=cover if isinstance(cover, str) else None
    )


async def _async_fetch_tiktok_oembed(hass: HomeAssistant, url: str) -> RecipeSource:
    """Fallback: read a TikTok video's caption through TikTok's oEmbed endpoint.

    TikTok has stopped including the caption there for some videos, so this
    is only tried when the video page itself has no caption data.
    """
    session = async_get_clientsession(hass)
    try:
        async with session.get(
            TIKTOK_OEMBED_URL,
            params={"url": url},
            headers=HEADERS,
            timeout=FETCH_TIMEOUT,
        ) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
    except (ClientError, TimeoutError, ValueError) as err:
        _LOGGER.debug("TikTok oEmbed failed for %s: %s", url, err)
        raise error("tiktok_no_caption") from err

    caption = (data.get("title") or "").strip()
    if not caption:
        raise error("tiktok_no_caption")
    author = data.get("author_name")
    text = f"TikTok video by {author}\n\n{caption}" if author else caption
    return RecipeSource(text=text, url=url, image_url=data.get("thumbnail_url"))


async def _async_get_page(hass: HomeAssistant, url: str) -> tuple[str, str]:
    """Download a page. Returns the final URL after redirects and the HTML."""
    session = async_get_clientsession(hass)
    reason = "too many redirects"
    try:
        # Follow redirects by hand, so each hop is checked to be public.
        for _hop in range(MAX_REDIRECTS + 1):
            if not is_public_url(url):
                reason = "not a public address"
                break
            async with session.get(
                url, headers=HEADERS, timeout=FETCH_TIMEOUT, allow_redirects=False
            ) as resp:
                if resp.status in REDIRECTS and resp.headers.get("Location"):
                    url = urljoin(url, resp.headers["Location"])
                    continue
                return await _async_read_page(resp)
    except ClientResponseError as err:
        reason = f"HTTP {err.status}"
    except (ClientError, TimeoutError) as err:
        reason = type(err).__name__
    _LOGGER.warning("Could not fetch %s: %s", url, reason)
    raise error("fetch_failed", url=url, reason=reason)


async def _async_read_page(resp: ClientResponse) -> tuple[str, str]:
    url = str(resp.url)
    if resp.status in _REFUSED_STATUSES:
        _LOGGER.info("%s refused automated access (HTTP %s)", url, resp.status)
        raise error("site_refused", url=url)
    resp.raise_for_status()
    body = bytearray()
    async for chunk in resp.content.iter_chunked(64 * 1024):
        body.extend(chunk)
        if len(body) >= MAX_PAGE_BYTES:
            _LOGGER.info("%s is larger than %d bytes; cut off", url, len(body))
            break
    encoding = resp.get_encoding() if resp.charset else "utf-8"
    try:
        return url, body.decode(encoding, errors="replace")
    except LookupError:
        return url, body.decode("utf-8", errors="replace")


async def async_fetch_source(hass: HomeAssistant, url: str) -> RecipeSource:
    """Fetch a URL and return the text to extract a recipe from."""
    final_url, html = await _async_get_page(hass, url)

    # Checked after redirects, so short links (vm.tiktok.com) work too.
    if is_tiktok(final_url):
        source = await hass.async_add_executor_job(_parse_tiktok_page, html, final_url)
        return source or await _async_fetch_tiktok_oembed(hass, final_url)

    source = await hass.async_add_executor_job(_parse_page, html, url, final_url)
    if not source.text:
        raise error("no_recipe_found")
    return source
