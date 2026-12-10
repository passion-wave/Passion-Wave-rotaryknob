"""4.1 beta.7: Spotify search for the knob's web interface without a Spotify app.

The web interface searched Spotify itself, which needs an own Spotify app
(client ID). In Music Assistant mode the knob asks Home Assistant instead,
and Music Assistant searches with its own Spotify login:

    s:<seq>:<types>:<query>   search; <types> filters by letters (p playlist,
                              a album, c podcast; empty = all). An empty
                              query lists the Music Assistant library of the
                              first chosen type (playlists by default).

Home Assistant answers with the S3 action ``pw_search_results`` (one JSON
string: state, q, items[id, kind, title, cover, info]). Every item is a valid
knob catalog entry: Spotify items as ``spotify:<type>:<id>`` (both routes),
other Music Assistant items as ``ma:<uri>`` (Music Assistant only). Podcasts
are always ``ma:`` entries of kind "podcast" (the catalog has no Spotify show).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from . import catalog
from .catalog_sync import _mass, _value, s3_action
from .const import CONF_MA_CONFIG_ENTRY_ID

_LOGGER = logging.getLogger(__name__)

RESULTS_ACTION = "pw_search_results"
SEARCH_TYPES = ["playlist", "album", "podcast"]
TYPE_LETTERS = {"p": "playlist", "a": "album", "c": "podcast"}
SEARCH_LIMIT = 10  # per type
LIBRARY_LIMIT = 50
MAX_QUERY = 64
MAX_ITEMS = 30
# Music Assistant provider URI of a Spotify item; the provider instance may
# carry a suffix ("spotify--P6bF5buK://playlist/37i9dQZF1EIhbb05MSdzdC").
_SPOTIFY_MA_URI = re.compile(r"^spotify(?:--[0-9A-Za-z]+)?://(playlist|album|track)/([0-9A-Za-z]{22})$")
_INFO = {"playlist": "Playlist", "album": "Album", "track": "Titel", "podcast": "Podcast"}
UNTITLED = {"playlist": "Playlist ohne Namen", "album": "Album ohne Namen", "podcast": "Podcast ohne Namen"}
# A provider instance suffix ("spotify--P6bF5buK://") is not a catalog URI;
# Music Assistant also resolves the plain provider domain ("spotify://").
_INSTANCE = re.compile(r"^([a-z_]+)--[0-9A-Za-z]+://")


def spotify_id(uri: str) -> str:
    """spotify:<type>:<id> of a Music Assistant Spotify URI, else ""."""
    match = _SPOTIFY_MA_URI.match(uri)
    return catalog.spotify_uri(f"spotify:{match[1]}:{match[2]}") if match else ""


def parse_types(text: str) -> tuple[list[str], str]:
    """(media types, query) of "<types>:<query>"; firmware without a filter sends the bare query."""
    letters, sep, query = text.partition(":")
    if sep and len(letters) <= len(TYPE_LETTERS) and all(c in TYPE_LETTERS for c in letters):
        types = [TYPE_LETTERS[c] for c in TYPE_LETTERS if c in letters]
        return types or list(SEARCH_TYPES), query
    return list(SEARCH_TYPES), text


def ma_uri(uri: str) -> str:
    """Catalog form of a Music Assistant URI (without the provider instance)."""
    return _INSTANCE.sub(r"\1://", uri)


def _title(name: str) -> str:
    title = name.strip()[: catalog.MAX_TITLE]
    while len(title.encode()) > catalog.MAX_TITLE:
        title = title[:-1]
    return title


def _info(media_type: str, item: dict[str, Any]) -> str:
    owner = str(item.get("owner") or item.get("publisher") or "")
    artists = ", ".join(str(a.get("name", "")) for a in item.get("artists") or () if isinstance(a, dict))
    extra = artists or owner
    return f"{_INFO.get(media_type, media_type)} · {extra}" if extra else _INFO.get(media_type, media_type)


async def _to_entry(mass: Any, media_type: str, item: dict[str, Any]) -> dict[str, Any] | None:
    """Catalog entry for one search result, None when the knob cannot store it."""
    uri = str(item.get("uri") or "")
    cover = str(item.get("image") or "")
    entry: dict[str, Any] | None = None
    if media_type == "podcast":  # no lookup: the search result has all a podcast entry needs
        entry = {"id": f"ma:{ma_uri(uri)}", "kind": "podcast", "title": _title(str(item.get("name") or "")),
                 "cover": cover if catalog.is_http_url(cover) else "", "routes": catalog.ROUTE_MA}
    elif content_id := spotify_id(uri):
        entry = {"id": content_id, "kind": "playlist", "title": _title(str(item.get("name") or "")),
                 "cover": cover if catalog.is_http_url(cover) else ""}
    else:  # library:// and other providers: what Music Assistant maps it to
        try:
            found = await catalog.resolve_with_mass(mass, uri)
        except Exception:  # noqa: BLE001 - one unknown item must not end the search
            found = None
        if found is not None:
            entry = catalog.item_from_resolved(found, "playlist")
            if not entry.get("cover") and catalog.is_http_url(cover):
                entry["cover"] = cover
    if entry is not None and entry.get("title") in ("", uri):  # MA playlist without a name
        entry["title"] = UNTITLED.get(media_type, UNTITLED["playlist"])
    if entry is None or catalog.validate(entry):
        return None
    # The catalog plays an "ma:" entry as its kind (playlist): only playlists.
    if entry["id"].startswith("ma:") and media_type not in ("playlist", "podcast"):
        return None
    entry["info"] = _info(media_type, item) + ("" if entry["id"].startswith("spotify:") else " · nur Music Assistant")
    return entry


async def async_search(
    hass: HomeAssistant, entry: Any, query: str, types: list[str] | None = None
) -> list[dict[str, Any]]:
    """Catalog entries for a query; an empty query lists the library (first chosen type)."""
    types = types or list(SEARCH_TYPES)
    mass = _mass(hass, entry)
    config_entry_id = _value(entry, CONF_MA_CONFIG_ENTRY_ID)
    found: list[tuple[str, dict[str, Any]]] = []
    if query:
        response = await hass.services.async_call(
            "music_assistant", "search",
            {"config_entry_id": config_entry_id, "name": query, "media_type": types, "limit": SEARCH_LIMIT},
            blocking=True, return_response=True,
        )
        for media_type in types:
            for item in (response or {}).get(f"{media_type}s", []) or []:
                if isinstance(item, dict):
                    found.append((media_type, item))
    else:
        response = await hass.services.async_call(
            "music_assistant", "get_library",
            {"config_entry_id": config_entry_id, "media_type": types[0], "limit": LIBRARY_LIMIT,
             "order_by": "sort_name"},
            blocking=True, return_response=True,
        )
        found = [(types[0], item) for item in (response or {}).get("items", []) or [] if isinstance(item, dict)]
    entries = await asyncio.gather(*(_to_entry(mass, media_type, item) for media_type, item in found))
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in entries:
        if item is not None and item["id"] not in seen:
            seen.add(item["id"])
            items.append(item)
    return items[:MAX_ITEMS]


async def async_handle_request(hass: HomeAssistant, entry: Any, seq: int, query: str) -> None:
    service = s3_action(hass, entry, RESULTS_ACTION)
    if service is None:  # firmware before beta.7
        return
    types, query = parse_types(query)
    query = query.strip()[:MAX_QUERY]
    try:
        answer: dict[str, Any] = {
            "state": "done", "q": query, "items": await async_search(hass, entry, query, types)}
    except (HomeAssistantError, ValueError) as err:
        _LOGGER.debug("Search %s failed: %s", seq, err)
        answer = {"state": "error", "q": query, "error": str(err)[:120], "items": []}
    payload = json.dumps(answer, ensure_ascii=False, separators=(",", ":"))
    while len(payload.encode()) > 7600 and answer["items"]:  # S3 bound: 8 KB
        answer["items"].pop()
        payload = json.dumps(answer, ensure_ascii=False, separators=(",", ":"))
    await hass.services.async_call("esphome", service, {"payload": payload}, blocking=False)
