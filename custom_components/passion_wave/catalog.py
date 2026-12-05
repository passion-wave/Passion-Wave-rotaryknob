"""4.1 knob media catalog: reference rules and migration of the HA approvals.

Mirrors ``esphome/pw_catalog_core.h``; both are checked against the shared
fixtures in ``tests/fixtures/catalog``. Importable without Home Assistant.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

ROUTE_SONOS = 1
ROUTE_MA = 2
ROUTE_ALL = 3
MAX_ITEMS = 100
MAX_TITLE = 80
MAX_URL = 400
VERSION = 1

_BASE62 = re.compile(r"^[0-9A-Za-z]{22}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_HEX16 = re.compile(r"^[0-9a-f]{16}$")
_MA_URI = re.compile(r"^[a-z_]+://[a-z]+/[^\x00-\x20]+$")
_SPOTIFY_TYPES = ("playlist", "album", "track")
CATEGORIES = ("playlist", "radio", "podcast")


def is_http_url(url: str) -> bool:
    if not isinstance(url, str) or len(url.encode()) > MAX_URL:
        return False
    if url.startswith("https://"):
        rest = url[8:]
    elif url.startswith("http://"):
        rest = url[7:]
    else:
        return False
    return bool(rest) and not any(
        ord(c) <= 0x20 or c in '"<>' or ord(c) == 0x7F for c in url
    )


def radio_url_id(url: str) -> str:
    """FNV-1a 64 of the stream URL, as in the firmware."""
    value = 0xCBF29CE484222325
    for byte in url.encode():
        value ^= byte
        value = (value * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"radio:url:{value:016x}"


def spotify_uri(raw: str) -> str:
    for kind in _SPOTIFY_TYPES:
        prefix = f"spotify:{kind}:"
        if raw.startswith(prefix):
            ident = raw[len(prefix):]
        elif raw.startswith("https://open.spotify.com/"):
            at = raw.find(f"/{kind}/", 24)
            if at < 0:
                continue
            ident = raw[at + len(kind) + 2:]
        else:
            continue
        ident = re.split(r"[?#/&]", ident, maxsplit=1)[0]
        if _BASE62.match(ident):
            return prefix + ident
    return ""


def normalize_id(raw: str) -> str:
    if not isinstance(raw, str):
        return ""
    if spotify := spotify_uri(raw):
        return spotify
    if raw.startswith("radio:rb:"):
        return raw if _UUID.match(raw[9:]) else ""
    if raw.startswith("radio:url:"):
        return raw if _HEX16.match(raw[10:]) else ""
    if raw.startswith("ma:"):
        return raw if len(raw) - 3 <= MAX_URL and _MA_URI.match(raw[3:]) else ""
    if is_http_url(raw):
        return radio_url_id(raw)
    return ""


def default_routes(content_id: str) -> int:
    return ROUTE_MA if content_id.startswith("ma:") else ROUTE_ALL


def kind_for(content_id: str, given: str = "") -> str:
    if content_id.startswith("spotify:"):
        return "playlist"
    if content_id.startswith("radio:"):
        return "radio"
    return given if given in CATEGORIES else ""


def validate(item: dict[str, Any]) -> str:
    """Normalize ``item`` in place; return "" or the first bad field."""
    content_id = item.get("id", "")
    if not content_id or normalize_id(content_id) != content_id:
        return "id"
    given = item.get("kind", "") or ""
    kind = kind_for(content_id, given)
    if not kind or (given and given != kind):
        return "kind"
    item["kind"] = kind
    title = item.get("title", "")
    if not isinstance(title, str) or not title or len(title.encode()) > MAX_TITLE:
        return "title"
    if any(ord(c) < 0x20 for c in title):
        return "title"
    cover = item.get("cover", "") or ""
    if cover and not is_http_url(cover):
        return "cover"
    stream = item.get("stream", "") or ""
    if content_id.startswith("radio:"):
        if not is_http_url(stream):
            return "stream"
        if content_id.startswith("radio:url:") and radio_url_id(stream) != content_id:
            return "stream"
    elif stream:
        return "stream"
    allowed = default_routes(content_id)
    routes = int(item.get("routes", 0) or 0)
    if routes == 0:
        routes = allowed
    if routes & ~allowed:
        return "routes"
    item["routes"] = routes
    return ""


def dumps(items: Sequence[Mapping[str, Any]]) -> str:
    """Compact firmware JSON; default fields are omitted."""
    out = []
    for item in items:
        entry = {"id": item["id"], "kind": item["kind"], "title": item["title"]}
        for key in ("cover", "stream"):
            if item.get(key):
                entry[key] = item[key]
        if item.get("routes", default_routes(item["id"])) != default_routes(item["id"]):
            entry["routes"] = item["routes"]
        out.append(entry)
    return json.dumps({"v": VERSION, "items": out}, ensure_ascii=False, separators=(",", ":"))


def loads(text: str) -> list[dict[str, Any]]:
    """Parse and validate firmware JSON; invalid entries are dropped."""
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        return []
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in data.get("items", []) if isinstance(data, dict) else []:
        if not isinstance(raw, dict) or len(items) >= MAX_ITEMS:
            continue
        item = dict(raw)
        if validate(item) or item["id"] in seen:
            continue
        seen.add(item["id"])
        items.append(item)
    return items


# --------------------------------------------------------------- migration --


@dataclass(frozen=True, slots=True)
class Resolved:
    """What Music Assistant knows about one approved URI."""

    uri: str
    media_type: str
    name: str
    image: str = ""
    spotify: str = ""  # spotify:<type>:<id>
    radio_uuid: str = ""
    stream: str = ""


@dataclass(slots=True)
class MigrationResult:
    items: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)

    @property
    def summary(self) -> dict[str, Any]:
        routes = [item["routes"] for item in self.items]
        return {
            "items": len(self.items),
            "both_routes": routes.count(ROUTE_ALL),
            "music_assistant_only": routes.count(ROUTE_MA),
            "skipped": [{"uri": uri, "reason": reason} for uri, reason in self.skipped],
        }


def _approved_uris(options: Mapping[str, Any], category: str) -> tuple[str, list[str]]:
    values = options.get(f"visible_{category}s", [])
    if isinstance(values, str):
        values = [values]
    uris = [v for v in values if isinstance(v, str) and v.strip() and v != "__all__"]
    excluded = options.get(f"excluded_{category}s", [])
    mode = options.get(f"{category}_approval_mode", "allow_selected")
    if mode == "allow_all_except":
        return "all_except", [v for v in excluded if isinstance(v, str)]
    return "selected", list(dict.fromkeys(uris))


def item_from_resolved(found: Resolved, category: str) -> dict[str, Any]:
    image = found.image if is_http_url(found.image) else ""
    title = (found.name or found.uri).strip()[:MAX_TITLE]
    while len(title.encode()) > MAX_TITLE:
        title = title[:-1]
    if found.spotify and spotify_uri(found.spotify) == found.spotify:
        return {"id": found.spotify, "kind": "playlist", "title": title, "cover": image}
    if category == "radio" and is_http_url(found.stream):
        content_id = f"radio:rb:{found.radio_uuid}" if _UUID.match(found.radio_uuid) else radio_url_id(found.stream)
        return {"id": content_id, "kind": "radio", "title": title, "cover": image, "stream": found.stream}
    return {"id": f"ma:{found.uri}", "kind": category, "title": title, "cover": image, "routes": ROUTE_MA}


async def migrate_options(
    options: Mapping[str, Any],
    resolve: Callable[[str], Awaitable[Resolved | None]],
    list_library: Callable[[str], Awaitable[list[str]]],
) -> MigrationResult:
    """Turn the V4 approval options into knob catalog entries (E2, E8, E9)."""
    result = MigrationResult()
    seen: set[str] = set()
    for category in CATEGORIES:
        mode, uris = _approved_uris(options, category)
        if mode == "all_except":
            excluded = set(uris)
            uris = [uri for uri in await list_library(category) if uri not in excluded]
        for uri in uris:
            if len(result.items) >= MAX_ITEMS:
                result.skipped.append((uri, "limit"))
                continue
            try:
                found = await resolve(uri)
            except Exception:  # noqa: BLE001 - one bad entry must not stop the migration
                found = None
            if found is None:
                result.skipped.append((uri, "unresolved"))
                continue
            item = item_from_resolved(found, category)
            if error := validate(item):
                result.skipped.append((uri, error))
                continue
            if item["id"] in seen:
                result.skipped.append((uri, "duplicate"))
                continue
            seen.add(item["id"])
            result.items.append(item)
    return result


async def resolve_with_mass(mass: Any, uri: str) -> Resolved | None:
    """Resolve one MA URI with the Music Assistant client (HA runtime_data)."""
    item = await mass.music.get_item_by_uri(uri)
    if item is None:
        return None
    media_type = getattr(getattr(item, "media_type", ""), "value", None) or str(getattr(item, "media_type", ""))
    try:
        image = mass.get_media_item_image_url(item) or ""
    except Exception:  # noqa: BLE001 - a missing image is not an error
        image = ""
    spotify = radio_uuid = stream = ""
    for mapping in getattr(item, "provider_mappings", ()) or ():
        domain = getattr(mapping, "provider_domain", "")
        if domain == "spotify" and media_type in _SPOTIFY_TYPES and not spotify:
            spotify = spotify_uri(f"spotify:{media_type}:{getattr(mapping, 'item_id', '')}")
        elif domain == "radiobrowser" and not radio_uuid:
            radio_uuid = str(getattr(mapping, "item_id", ""))
            stream = str(getattr(mapping, "url", "") or "")
    return Resolved(uri, media_type, str(getattr(item, "name", "") or ""), image, spotify, radio_uuid, stream)
