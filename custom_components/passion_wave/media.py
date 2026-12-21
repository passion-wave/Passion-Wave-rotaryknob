"""Bounded Music Assistant response handling for PassionWave."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PlaybackCommand:
    """One immutable desired playback target."""

    generation: int
    kind: int
    index: int
    media_id: str
    media_type: str
    request: int = 0


@dataclass(frozen=True, slots=True)
class MediaApproval:
    """Apply one category's explicit inclusion or exclusion list."""

    allow_all: bool
    uris: frozenset[str]

    def allows(self, uri: str) -> bool:
        return bool(uri) and (uri not in self.uris if self.allow_all else uri in self.uris)


async def async_reset_play_modes(hass: Any, entity_id: str) -> None:
    """Start new media in order and without repeating its first title.

    PW-MEDIA-014: Music Assistant keeps shuffle and repeat of the previous
    queue for a playlist. The direct Sonos route starts the same way. "Repeat
    all" set in the app stays. A refusal must never stop the playback.
    """
    state = hass.states.get(entity_id)
    if state is None:
        return
    calls: list[tuple[str, dict[str, Any]]] = []
    if state.attributes.get("shuffle"):
        calls.append(("shuffle_set", {"shuffle": False}))
    if state.attributes.get("repeat") == "one":
        calls.append(("repeat_set", {"repeat": "off"}))
    for service, data in calls:
        try:
            await hass.services.async_call(
                "media_player", service, {"entity_id": entity_id, **data}, blocking=True
            )
        except Exception as err:  # noqa: BLE001 - the player may refuse it
            _LOGGER.warning("%s was not accepted by %s: %s", service, entity_id, err)


class LatestPlaybackQueue:
    """Collapse pending playback requests while preserving active generations."""

    def __init__(self) -> None:
        self._generation = 0
        self._latest: PlaybackCommand | None = None

    def submit(
        self,
        *,
        kind: int,
        index: int,
        media_id: str,
        media_type: str,
        request: int = 0,
    ) -> PlaybackCommand:
        """Replace the desired target and return its unique generation."""
        self._generation += 1
        self._latest = PlaybackCommand(
            generation=self._generation,
            kind=kind,
            index=index,
            media_id=media_id,
            media_type=media_type,
            request=request,
        )
        return self._latest

    def latest_after(self, generation: int) -> PlaybackCommand | None:
        """Return the newest target only when it has not been handled yet."""
        if self._latest is None or self._latest.generation <= generation:
            return None
        return self._latest

    def is_current(self, generation: int) -> bool:
        """Return whether a completion still belongs to the desired target."""
        return self._latest is not None and self._latest.generation == generation

    def complete(self, generation: int) -> None:
        """Forget a completed target without clearing a newer submission."""
        if self.is_current(generation):
            self._latest = None


def bounded_page(offset: int, limit: int, maximum: int) -> tuple[int, int]:
    """Return safe paging values."""
    return max(0, int(offset)), min(max(1, int(limit)), maximum)


def configured_media_uris(configured: Any) -> list[str]:
    """Read stable media IDs from saved options, ignoring the old wildcard."""
    if isinstance(configured, str):
        configured = [configured]
    if not isinstance(configured, Sequence):
        return []
    return list(dict.fromkeys(
        uri for uri in configured
        if isinstance(uri, str) and uri.strip() and uri != "__all__"
    ))


def empty_media_page(offset: int, limit: int) -> dict[str, Any]:
    """Return an authoritative empty catalog in the firmware paging format."""
    return {
        "offset": offset,
        "limit": limit,
        "returned": 0,
        "total": 0,
        "has_more": False,
        "items": [],
    }


def _as_mapping(value: Any) -> Mapping[str, Any]:
    """Return mappings and Home Assistant response objects as dictionaries."""
    if isinstance(value, Mapping):
        return value
    as_dict = getattr(value, "as_dict", None)
    if callable(as_dict):
        converted = as_dict()
        if isinstance(converted, Mapping):
            return converted
    return {}


def unwrap_response(response: Any) -> Mapping[str, Any]:
    """Unwrap the response envelopes used by HA and ESPHome actions."""
    current = _as_mapping(response)
    for key in ("response", "service_response", "result", "content"):
        nested = current.get(key)
        converted = _as_mapping(nested)
        if converted:
            current = converted
    return current


def normalize_library_page(
    response: Any,
    media_type: str,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    """Normalize a Music Assistant library page into the firmware contract."""
    root = unwrap_response(response)
    source = root.get("items", [])
    items = (
        source if isinstance(source, Sequence) and not isinstance(source, str) else []
    )

    normalized: list[dict[str, str]] = []
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            continue
        name = str(
            item.get("name") or item.get("title") or f"Eintrag {offset + index + 1}"
        )
        uri = str(
            item.get("uri") or item.get("id") or item.get("media_content_id") or ""
        )
        item_id = str(item.get("item_id") or item.get("playlist_item_id") or "")
        normalized.append(
            {
                "name": name,
                "title": name,
                "uri": uri,
                "item_id": item_id,
                "media_type": str(
                    item.get("media_type") or item.get("type") or media_type
                ),
            }
        )

    returned = len(normalized)
    explicit_more = root.get("has_more")
    has_more = bool(explicit_more) if explicit_more is not None else returned >= limit
    total_value = root.get("total")
    try:
        total = max(offset + returned, int(total_value))
    except (TypeError, ValueError):
        # Music Assistant currently omits a total. A full page therefore means
        # "unknown total", not "this page ends the catalog".
        total = 0 if has_more else offset + returned
    if total > offset + returned:
        has_more = True

    return {
        "offset": offset,
        "limit": limit,
        "returned": returned,
        "total": total,
        "has_more": has_more,
        "items": normalized,
    }


async def filtered_library_page(
    fetch: Callable[[int, int], Awaitable[Any]],
    approval: MediaApproval,
    media_type: str,
    offset: int,
    limit: int,
    source_limit: int,
) -> dict[str, Any]:
    """Paginate after filtering, so exclusions never shift or truncate a page."""
    if not approval.uris:
        if not approval.allow_all:
            return empty_media_page(offset, limit)
        return normalize_library_page(await fetch(offset, limit), media_type, offset, limit)

    visible: dict[str, dict[str, str]] = {}
    source_offset = 0
    previous_page: tuple[str, ...] | None = None
    complete = True
    while True:
        raw = await fetch(source_offset, source_limit)
        source = normalize_library_page(raw, media_type, source_offset, source_limit)
        items = source["items"]
        identity = tuple(item["uri"] for item in items)
        if not identity or identity == previous_page:
            break
        previous_page = identity
        for item in items:
            uri = item["uri"]
            if approval.allows(uri):
                visible.setdefault(uri, item)
        if not source["has_more"] or (not approval.allow_all and len(visible) == len(approval.uris)):
            break
        if len(visible) > offset + limit:
            complete = False
            break
        source_offset += source["returned"]

    page = list(visible.values())[offset : offset + limit]
    return {
        "offset": offset,
        "limit": limit,
        "returned": len(page),
        "total": len(visible) if complete else 0,
        "has_more": offset + len(page) < len(visible),
        "items": page,
    }


def normalize_browse_page(
    response: Any,
    entity_id: str,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    """Slice a browse_media tree in HA before it reaches the bridge."""
    root = unwrap_response(response)
    node: Any = root.get(entity_id, root)
    node = unwrap_response(node)
    source = node.get("children", [])
    children = (
        source if isinstance(source, Sequence) and not isinstance(source, str) else []
    )
    total = len(children)

    items: list[dict[str, Any]] = []
    for item in children[offset : offset + limit]:
        if not isinstance(item, Mapping):
            continue
        title = str(item.get("title") or item.get("name") or "")
        artist = str(item.get("artist") or "")
        artists = item.get("artists")
        if (
            not artist
            and isinstance(artists, Sequence)
            and not isinstance(artists, str)
            and artists
        ):
            first_artist = artists[0]
            artist = str(
                first_artist.get("name", "")
                if isinstance(first_artist, Mapping)
                else first_artist
            )
        # Music Assistant's HA browse adapter encodes the first artist into
        # the title as "Artist - Track" instead of exposing an artists field.
        if not artist and " - " in title:
            artist, title = title.split(" - ", 1)
        items.append(
            {
                "name": title,
                "title": title,
                "uri": str(item.get("media_content_id") or item.get("uri") or ""),
                "media_type": str(item.get("media_content_type") or "track"),
                "artists": [{"name": artist}] if artist else [],
                "image": str(item.get("thumbnail") or item.get("image") or ""),
            }
        )

    return {
        "offset": offset,
        "limit": limit,
        "returned": len(items),
        "total": total,
        "has_more": offset + len(items) < total,
        "items": items,
    }
