"""4.1 beta.3 cover carousel, Music Assistant route (docs/v41-turnpilot-benchmark.md).

On the full-screen cover the knob browses the queue of its Music Assistant
player. The S3 publishes a request on its text sensor "PassionWave Queue
Request":

    w:<seq>:<start>:<count>   queue window; start -1 = the page around the
                              playing track
    p:<seq>:<queue_item_id>   start this queue item

Home Assistant answers a window with the S3 action ``pw_queue_window``
(one JSON string: seq, queue, current, total, start, items[t, a, i, r]).
Cover URLs come from the Music Assistant image proxy at 256 px; the S3
downloads and scales them itself.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import logging
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from .catalog_sync import _mass, _value, s3_action
from .const import CONF_MEDIA_PLAYER, CONF_S3_CONFIG_ENTRY_ID
from .entity import entity_by_original_name

_LOGGER = logging.getLogger(__name__)

REQUEST_ORIGINAL_NAME = "PassionWave Queue Request"
WINDOW_ACTION = "pw_queue_window"
PAGE = 10
MAX_COUNT = 20
TEXT_LIMIT = 80
IMAGE_SIZE = 256


def parse_request(text: str) -> tuple[str, int, int, int, str] | None:
    """(kind, seq, start, count, ref) of a request, None when malformed."""
    parts = text.split(":", 2)
    if len(parts) != 3 or parts[0] not in ("w", "p"):
        return None
    try:
        seq = int(parts[1])
    except ValueError:
        return None
    if parts[0] == "p":
        ref = parts[2].strip()
        return ("p", seq, 0, 0, ref) if ref else None
    try:
        start_text, count_text = parts[2].split(":", 1)
        start, count = int(start_text), int(count_text)
    except ValueError:
        return None
    if start < -1 or count < 1:
        return None
    return "w", seq, start, min(count, MAX_COUNT), ""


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
    """Repairs the weserv thumbnail URL of music-assistant-client 1.6.

    The client writes ``w=$256&h=$256``; weserv then ignores the size and
    sends the full image (640 px Spotify covers: about 6x the bytes).
    """
    if url.startswith("https://images.weserv.nl/"):
        return url.replace("&w=$", "&w=").replace("&h=$", "&h=")
    return url


def _image(mass: Any, item: Any) -> str:
    try:
        url = mass.get_media_item_image_url(item, size=IMAGE_SIZE) or ""
    except TypeError:  # older client without size
        url = mass.get_media_item_image_url(item) or ""
    except Exception:  # noqa: BLE001 - a missing image is not an error
        return ""
    return _thumb(url)


async def async_window(hass: HomeAssistant, entry: Any, start: int, count: int) -> dict[str, Any]:
    """Queue window for the knob; start -1 = the page around the playing track."""
    mass = _mass(hass, entry)
    queue = await _queue(mass, _player_id(hass, entry))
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


async def async_play(hass: HomeAssistant, entry: Any, queue_item_id: str) -> None:
    mass = _mass(hass, entry)
    queue = await _queue(mass, _player_id(hass, entry))
    await mass.player_queues.play_index(queue.queue_id, queue_item_id)


async def async_handle_request(hass: HomeAssistant, entry: Any, text: str) -> None:
    request = parse_request(text)
    if request is None:
        _LOGGER.debug("Ignoring malformed queue request %r", text)
        return
    kind, seq, start, count, ref = request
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
