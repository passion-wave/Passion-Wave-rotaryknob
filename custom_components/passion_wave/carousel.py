"""4.1 beta.3 cover carousel, Music Assistant route (docs/v41-turnpilot-benchmark.md).

On the full-screen cover the knob browses the queue of its Music Assistant
player. The S3 publishes a request on its text sensor "PassionWave Queue
Request":

    w:<seq>:<start>:<count>   queue window; start -1 = the page around the
                              playing track
    p:<seq>:<queue_item_id>   start this queue item
    c:<seq>:<catalog id>      beta.5: start this entry of the knob catalog
                              (the knob's list; the Bridge only knows the
                              HA library and played its entry at the same
                              index, test 3)
    f:<seq>                   beta.6: list the photo sources (photos.py)
    F:<seq>:<source id>       beta.6: show this photo source
    W:<seq>:<start>:<count>   beta.7: titles of the picker (the MA queue)
    s:<seq>:<query>           beta.7: Spotify search of the web interface
                              through Music Assistant (search.py)

Home Assistant answers a catalog start ("c:") and a title page ("W:") with
the S3 action ``pw_picker_titles`` (one JSON string: req = kind and seq of
the request, then ok with start, total, items[t, a, r] or error, with
reason "throttled" or "slow" when the knob can name it). The knob
closes its picker on the answer to "c:" and lists the queue as the
playlist's titles; a title is a queue item ("p:"). beta.5/6 left the picker
open and asked the Bridge for the titles at the catalog index (2026-12-10).

Home Assistant answers a window with the S3 action ``pw_queue_window``
(one JSON string: seq, queue, current, total, start, items[t, a, i, r]).
Cover URLs come from the Music Assistant image proxy at 256 px; the S3
downloads and scales them itself.

beta.4: while a single radio station plays (the knob's radio list replaces
the queue with one item), the carousel pages through the knob's approved
radio list instead; the reference is then the station URI and a tap starts
it like the list on the knob (``music_assistant.play_media``, replace).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
import time
import logging
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from . import catalog, photos, search
from .catalog_sync import _mass, _value, async_export, s3_action
from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_LIMIT,
    ATTR_MEDIA_TYPE,
    ATTR_OFFSET,
    CONF_MEDIA_PLAYER,
    CONF_S3_CONFIG_ENTRY_ID,
    DOMAIN,
    SERVICE_GET_LIBRARY,
)
from .entity import entity_by_original_name
from .media import async_reset_play_modes

_LOGGER = logging.getLogger(__name__)

REQUEST_ORIGINAL_NAME = "PassionWave Queue Request"
WINDOW_ACTION = "pw_queue_window"
TITLES_ACTION = "pw_picker_titles"
ERROR_LIMIT = 120
PAGE = 10
MAX_COUNT = 20
TEXT_LIMIT = 80
IMAGE_SIZE = 256
RADIO_LIMIT = 60
RADIO_QUEUE = "radio"


def parse_request(text: str) -> tuple[str, int, int, int, str] | None:
    """(kind, seq, start, count, ref) of a request, None when malformed."""
    parts = text.split(":", 2)
    if parts[0] == "s" and len(parts) == 3:  # the query may be empty or hold ":"
        try:
            return "s", int(parts[1]), 0, 0, parts[2]
        except ValueError:
            return None
    if parts[0] == "f" and len(parts) == 2:
        try:
            return "f", int(parts[1]), 0, 0, ""
        except ValueError:
            return None
    if len(parts) != 3 or parts[0] not in ("w", "W", "p", "c", "F"):
        return None
    try:
        seq = int(parts[1])
    except ValueError:
        return None
    if parts[0] in ("p", "c", "F"):
        ref = parts[2].strip()
        return (parts[0], seq, 0, 0, ref) if ref else None
    try:
        start_text, count_text = parts[2].split(":", 1)
        start, count = int(start_text), int(count_text)
    except ValueError:
        return None
    if start < (0 if parts[0] == "W" else -1) or count < 1:
        return None
    return parts[0], seq, start, min(count, MAX_COUNT), ""


def _player_id(hass: HomeAssistant, entry: Any) -> str:
    """Music Assistant player id of the configured media player (its unique id)."""
    entity_id = _value(entry, CONF_MEDIA_PLAYER)
    registry_entry = er.async_get(hass).async_get(entity_id) if entity_id else None
    if registry_entry is None or registry_entry.platform != "music_assistant":
        raise HomeAssistantError("The knob's media player is not a Music Assistant player")
    return registry_entry.unique_id


async def _queue(mass: Any, player_id: str) -> Any:
    """Active queue of the player (a grouped player plays the group's queue)."""
    queues = mass.player_queues
    try:
        queue = await queues.get_active_queue(player_id)
    except Exception:  # noqa: BLE001 - older servers: use the cached queues
        queue = None
    if queue is None:
        player = mass.players.get(player_id) if hasattr(mass, "players") else None
        source = getattr(player, "active_source", None)
        queue = (queues.get(source) if source else None) or queues.get(player_id)
    if queue is None:
        raise HomeAssistantError("The Music Assistant player has no queue")
    return queue


def _artist(item: Any) -> str:
    media = getattr(item, "media_item", None)
    artists = getattr(media, "artists", None) or ()
    names = [str(getattr(artist, "name", "") or "") for artist in artists]
    return ", ".join(name for name in names if name)


def _thumb(url: str) -> str:
    """Cover URL the knob can decode quickly: a small JPEG.

    music-assistant-client 1.6 writes ``w=$256&h=$256``; weserv then ignores
    the size and sends the full image (640 px Spotify covers: about 6x the
    bytes). PNG and WebP station logos are converted to JPEG (weserv
    ``output=jpg``, image proxy ``fmt=jpg``).
    """
    if url.startswith("https://images.weserv.nl/"):
        url = url.replace("&w=$", "&w=").replace("&h=$", "&h=")
        return url if "output=" in url else f"{url}&output=jpg"
    if "/imageproxy" in url and "fmt=" not in url:
        return f"{url}{'&' if '?' in url else '?'}fmt=jpg"
    return url


def _image(mass: Any, item: Any) -> str:
    try:
        url = mass.get_media_item_image_url(item, size=IMAGE_SIZE) or ""
    except TypeError:  # older client without size
        url = mass.get_media_item_image_url(item) or ""
    except Exception:  # noqa: BLE001 - a missing image is not an error
        return ""
    return _thumb(url)


def _media_type(item: Any) -> str:
    value = getattr(item, "media_type", "")
    return str(getattr(value, "value", value) or "")


def _playing_radio_uri(queue: Any) -> str:
    """URI of the single radio station the queue plays, else ""."""
    if int(getattr(queue, "items", 0) or 0) > 1:
        return ""
    media = getattr(getattr(queue, "current_item", None), "media_item", None)
    if media is None or _media_type(media) != "radio":
        return ""
    return str(getattr(media, "uri", "") or "")


async def _radio_list(hass: HomeAssistant, entry: Any) -> list[dict[str, Any]]:
    """The knob's radio list (approved stations, as on the knob)."""
    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_GET_LIBRARY,
        {
            ATTR_CONFIG_ENTRY_ID: entry.entry_id,
            ATTR_MEDIA_TYPE: "radio",
            ATTR_OFFSET: 0,
            ATTR_LIMIT: RADIO_LIMIT,
        },
        blocking=True,
        return_response=True,
    )
    items = (response or {}).get("items", []) if isinstance(response, dict) else []
    return [item for item in items if isinstance(item, dict) and item.get("uri")]


async def _radio_window(
    hass: HomeAssistant, entry: Any, mass: Any, playing_uri: str, start: int, count: int
) -> dict[str, Any] | None:
    stations = await _radio_list(hass, entry)
    uris = [str(item["uri"]) for item in stations]
    if playing_uri not in uris:
        return None
    current = uris.index(playing_uri)
    if start < 0:
        start = current - current % PAGE
    items = []
    for item in stations[start:start + count]:
        uri = str(item["uri"])
        image = ""
        try:
            image = _image(mass, await mass.music.get_item_by_uri(uri))
        except Exception:  # noqa: BLE001 - a station without logo is still listed
            image = ""
        items.append({
            "t": str(item.get("name") or item.get("title") or "")[:TEXT_LIMIT],
            "a": "",
            "i": image,
            "r": uri,
        })
    return {"queue": RADIO_QUEUE, "current": current, "total": len(stations), "start": start, "items": items}


async def async_window(hass: HomeAssistant, entry: Any, start: int, count: int) -> dict[str, Any]:
    """Queue window for the knob; start -1 = the page around the playing track."""
    mass = _mass(hass, entry)
    queue = await _queue(mass, _player_id(hass, entry))
    playing_radio = _playing_radio_uri(queue)
    if playing_radio:
        window = await _radio_window(hass, entry, mass, playing_radio, start, count)
        if window is not None:
            return window
    total = int(getattr(queue, "items", 0) or 0)
    current_index = getattr(queue, "current_index", None)
    current = int(current_index) if current_index is not None else -1
    if start < 0:
        anchor = max(current, 0)
        start = anchor - anchor % PAGE
    items = []
    if total > 0 and start < total:
        for item in await mass.player_queues.get_queue_items(queue.queue_id, limit=count, offset=start):
            media = getattr(item, "media_item", None)
            items.append({
                "t": str(getattr(media, "name", "") or getattr(item, "name", "") or "")[:TEXT_LIMIT],
                "a": _artist(item)[:TEXT_LIMIT],
                "i": _image(mass, item),
                "r": str(item.queue_item_id),
            })
    return {"queue": str(queue.queue_id), "current": current, "total": total, "start": start, "items": items}


async def async_play(hass: HomeAssistant, entry: Any, ref: str) -> None:
    """Start a queue item, or (radio list) a station URI from the knob's list."""
    if "://" in ref:
        if ref not in {str(item["uri"]) for item in await _radio_list(hass, entry)}:
            raise HomeAssistantError("The station is not in the knob's radio list")
        await hass.services.async_call(
            "music_assistant",
            "play_media",
            {
                "entity_id": _value(entry, CONF_MEDIA_PLAYER),
                "media_id": ref,
                "media_type": "radio",
                "enqueue": "replace",
            },
            blocking=True,
        )
        return
    mass = _mass(hass, entry)
    queue = await _queue(mass, _player_id(hass, entry))
    await mass.player_queues.play_index(queue.queue_id, ref)


def catalog_target(item: dict[str, Any]) -> tuple[str, str] | None:
    """(media_id, media_type) that Music Assistant plays for a catalog entry."""
    content_id = str(item.get("id", ""))
    if int(item.get("routes") or catalog.default_routes(content_id)) & catalog.ROUTE_MA == 0:
        return None
    if content_id.startswith("spotify:"):
        return content_id, content_id.split(":")[1]
    if content_id.startswith("radio:"):
        stream = str(item.get("stream", ""))
        return (stream, "radio") if catalog.is_http_url(stream) else None
    if content_id.startswith("ma:"):
        kind = str(item.get("kind", "")) or "playlist"
        return content_id[3:], "podcast" if kind == "podcast" else kind
    return None


# beta.7: reading the catalog from the S3 took up to 3 s before every start.
# HA keeps the last export per config entry; an entry it does not know (new
# or changed catalog) or an older copy reads the catalog again.
CATALOG_CACHE_SECONDS = 600.0
_catalog_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}


async def _catalog_item(hass: HomeAssistant, entry: Any, content_id: str) -> dict[str, Any] | None:
    key = str(getattr(entry, "entry_id", ""))
    cached = _catalog_cache.get(key)
    now = time.monotonic()
    if cached is not None and now - cached[0] < CATALOG_CACHE_SECONDS:
        item = next((i for i in cached[1] if i.get("id") == content_id), None)
        if item is not None:
            return item
    items = (await async_export(hass, entry))["items"]
    _catalog_cache[key] = (now, items)
    return next((i for i in items if i.get("id") == content_id), None)


# beta.14 (PW-MEDIA-013): Music Assistant waits out a Spotify limit for minutes.
# The knob stops waiting after 32 s without a reason, and each further tap sent
# one more play request into the same limit. One entry has one pending start,
# and the knob gets its answer before its own watchdog fires.
START_ANSWER_SECONDS = 25.0
REASON_THROTTLED = "throttled"
REASON_SLOW = "slow"
_THROTTLE_MARKS = ("rate limit", "rate-limit", "ratelimit", "too many requests", "429", "asked to wait")
_starts: dict[tuple[str, str], asyncio.Task[dict[str, Any]]] = {}


class StartPending(HomeAssistantError):
    """Music Assistant has not started the entry yet; the request stays open."""


def failure_reason(err: BaseException) -> str:
    """Reason the knob can name, "" for any other error."""
    if isinstance(err, StartPending):
        return REASON_SLOW
    text = str(err).lower()
    return REASON_THROTTLED if any(mark in text for mark in _THROTTLE_MARKS) else ""


async def async_start_once(hass: HomeAssistant, entry: Any, content_id: str) -> dict[str, Any]:
    """Start a catalog entry; further taps join a start that is still pending."""
    key = (str(getattr(entry, "entry_id", "")), content_id)
    task = _starts.get(key)
    if task is None:
        task = asyncio.create_task(async_play_catalog(hass, entry, content_id))
        _starts[key] = task

        def finished(done: asyncio.Task[dict[str, Any]]) -> None:
            if _starts.get(key) is done:
                del _starts[key]
            if not done.cancelled() and (err := done.exception()) is not None:
                _LOGGER.debug("Start of %s failed: %s", content_id, err)

        task.add_done_callback(finished)
    done, _pending = await asyncio.wait({task}, timeout=START_ANSWER_SECONDS)
    if not done:
        raise StartPending("Music Assistant has not started the entry yet")
    return task.result()


async def async_play_catalog(hass: HomeAssistant, entry: Any, content_id: str) -> dict[str, Any]:
    """Start one entry of the knob catalog; only approved entries play."""
    item = await _catalog_item(hass, entry, content_id)
    if item is None:
        raise HomeAssistantError("The entry is not in the knob catalog")
    target = catalog_target(item)
    if target is None:
        raise HomeAssistantError("The entry does not play with Music Assistant")
    media_id, media_type = target
    await async_reset_play_modes(hass, _value(entry, CONF_MEDIA_PLAYER))
    await hass.services.async_call(
        "music_assistant",
        "play_media",
        {
            "entity_id": _value(entry, CONF_MEDIA_PLAYER),
            "media_id": media_id,
            "media_type": media_type,
            "enqueue": "replace",
        },
        blocking=True,
    )
    return item


async def async_title_page(hass: HomeAssistant, entry: Any, start: int, count: int) -> dict[str, Any]:
    """One page of the queue as the picker's titles (no covers: text only)."""
    window = await async_window(hass, entry, start, count)
    if window.get("queue") == RADIO_QUEUE:  # stations are not a playlist's titles
        return {"start": start, "total": 0, "items": []}
    items = [{"t": item["t"], "a": item["a"], "r": item["r"]} for item in window["items"]]
    return {"start": window["start"], "total": window["total"], "items": items}


async def _answer_titles(hass: HomeAssistant, entry: Any, answer: dict[str, Any]) -> None:
    service = s3_action(hass, entry, TITLES_ACTION)
    if service is None:  # firmware before beta.7
        return
    payload = json.dumps(answer, ensure_ascii=False, separators=(",", ":"))
    await hass.services.async_call("esphome", service, {"payload": payload}, blocking=False)


async def async_handle_request(hass: HomeAssistant, entry: Any, text: str) -> None:
    request = parse_request(text)
    if request is None:
        _LOGGER.debug("Ignoring malformed queue request %r", text)
        return
    kind, seq, start, count, ref = request
    if kind in ("f", "F"):
        await photos.async_handle_request(hass, entry, kind, seq, ref)
        return
    if kind == "s":
        await search.async_handle_request(hass, entry, seq, ref)
        return
    if kind == "c":
        req = f"c{seq}"
        try:
            item = await async_start_once(hass, entry, ref)
        except Exception as err:
            failed = {"req": req, "error": str(err)[:ERROR_LIMIT]}
            if reason := failure_reason(err):
                failed["reason"] = reason
            await _answer_titles(hass, entry, failed)
            raise
        _LOGGER.debug("Catalog %s: started %s", seq, ref)
        answer: dict[str, Any] = {"req": req, "ok": True}
        if item.get("kind") == "playlist":
            try:
                answer.update(await async_title_page(hass, entry, 0, MAX_COUNT))
            except HomeAssistantError as err:
                _LOGGER.debug("Catalog %s: no titles (%s)", seq, err)
        await _answer_titles(hass, entry, answer)
        return
    if kind == "W":
        req = f"W{seq}"
        try:
            answer = {"req": req, "ok": True, **await async_title_page(hass, entry, start, count)}
        except HomeAssistantError as err:
            answer = {"req": req, "error": str(err)[:ERROR_LIMIT]}
        await _answer_titles(hass, entry, answer)
        return
    if kind == "p":
        await async_play(hass, entry, ref)
        _LOGGER.debug("Carousel %s: started queue item %s", seq, ref)
        return
    service = s3_action(hass, entry, WINDOW_ACTION)
    if service is None:
        return
    try:
        window = await async_window(hass, entry, start, count)
    except HomeAssistantError as err:
        _LOGGER.debug("Carousel %s: no queue (%s)", seq, err)
        window = {"queue": "", "current": -1, "total": 0, "start": max(start, 0), "items": []}
    window["seq"] = seq
    payload = json.dumps(window, ensure_ascii=False, separators=(",", ":"))
    await hass.services.async_call("esphome", service, {"payload": payload}, blocking=False)


class QueueRequests:
    """Follows the S3 request sensor; re-attaches when the entity appears later."""

    def __init__(self, hass: HomeAssistant, entry: Any) -> None:
        self.hass = hass
        self.entry = entry
        self.entity_id: str | None = None
        self._unsub: Callable[[], None] | None = None

    @callback
    def attach(self) -> None:
        entity_id = entity_by_original_name(
            self.hass, _value(self.entry, CONF_S3_CONFIG_ENTRY_ID), REQUEST_ORIGINAL_NAME
        )
        if entity_id == self.entity_id:
            return
        self.detach()
        self.entity_id = entity_id
        if entity_id is not None:
            self._unsub = async_track_state_change_event(self.hass, [entity_id], self._changed)

    @callback
    def detach(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        self.entity_id = None

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        if new_state is None or new_state.state in ("", STATE_UNKNOWN, STATE_UNAVAILABLE):
            return

        async def handle() -> None:
            try:
                await async_handle_request(self.hass, self.entry, new_state.state)
            except Exception as err:  # noqa: BLE001 - isolate device input
                _LOGGER.warning("PassionWave queue request failed: %s", err)

        self.hass.async_create_task(handle(), "PassionWave carousel request")
