"""beta.6: photos on the knob from a Home Assistant media source (backlog 10).

The parents choose the source in the knob's web interface (Music Assistant
mode only; Sonos Direkt has no Home Assistant). The S3 forwards the page's
requests on its sensor "PassionWave Queue Request":

    f:<seq>        list the photo sources
    F:<seq>:<id>   show this source from now on

Home Assistant answers with the S3 action ``pw_photo_sources`` (JSON
``{seq, state, selected, title, ready, items: [{i, t}]}``) and renders three
360 px JPEGs of the chosen source to
``www/passion-wave/photos/<config entry id>/photo-<n>.jpg``. The Bridge loads
them from there (dual-mcu-esp32-core.yaml); a new random pick every
``RENDER_INTERVAL`` keeps the frame changing.

A source is a media-source folder that holds images: iCloud albums and shared
streams, folders under "My media", uploaded images. Cloud folders can take a
minute to browse, so the list is built in the background and cached.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import random
import time
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store

from .catalog_sync import s3_action
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SOURCES_ACTION = "pw_photo_sources"
BASE_ACTION = "pw_photo_base"  # Bridge: HA's own address for the photo files
STORE_KEY = f"{DOMAIN}.photos"
STORE_VERSION = 1
DATA_KEY = f"{DOMAIN}_photos"

PHOTO_COUNT = 3  # slots the Bridge asks for (dual-mcu-esp32-core.yaml)
PHOTO_SIZE = 360  # the round display; the S3 decodes 360x360 JPEG
JPEG_QUALITY = 82
MAX_DOWNLOAD = 25 * 1024 * 1024
RENDER_INTERVAL = timedelta(minutes=30)
SOURCES_TTL = 30 * 60  # seconds
# A list with unreadable folders (an integration still starting after an HA
# restart, an iCloud login) is kept only briefly, so a reload finds them.
PARTIAL_TTL = 60  # seconds
BROWSE_TIMEOUT = 90  # seconds per folder; iCloud shared streams are slow
MAX_DEPTH = 4
MAX_BROWSES = 80
MAX_SOURCES = 40
TITLE_LIMIT = 60
PAYLOAD_LIMIT = 7800  # the S3 action keeps payloads below 8 KB

# Roots without photo albums: live cameras and recordings, audio, and image
# entities (router Wi-Fi QR codes, maps), which are no photos.
SKIPPED_ROOTS = frozenset({"camera", "image", "netatmo", "radio_browser", "tts"})


@dataclass(frozen=True)
class Source:
    """One photo folder."""

    id: str
    title: str
    content_id: str


def source_id(content_id: str) -> str:
    """Short, stable id the knob can store and send back."""
    return hashlib.sha1(content_id.encode()).hexdigest()[:10]


def photo_dir(hass: HomeAssistant, entry_id: str) -> Path:
    """Folder the Bridge downloads this knob's photos from (``/local/...``)."""
    return Path(hass.config.path("www", "passion-wave", "photos", entry_id))


def _root_key(content_id: str) -> str:
    rest = content_id.removeprefix("media-source://")
    return rest.split("/", 1)[0]


def _is_image(node: Any) -> bool:
    media_class = str(getattr(node, "media_class", "") or "")
    content_type = str(getattr(node, "media_content_type", "") or "")
    return media_class == "image" or content_type.startswith("image/")


def _title(root_title: str, node_title: str) -> str:
    title = node_title if node_title == root_title else f"{root_title} · {node_title}"
    return title[:TITLE_LIMIT]


def payload(seq: int, state: str, sources: list[Source], selected: dict[str, Any] | None,
            ready: bool) -> str:
    """Answer for the knob, below the S3 action's size limit."""
    data: dict[str, Any] = {
        "seq": seq,
        "state": state,
        "selected": (selected or {}).get("id", ""),
        "title": (selected or {}).get("title", ""),
        "ready": ready,
        "items": [],
    }
    for source in sources[:MAX_SOURCES]:
        data["items"].append({"i": source.id, "t": source.title})
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if len(text.encode()) > PAYLOAD_LIMIT:
            data["items"].pop()
            break
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def render_jpeg(raw: bytes) -> bytes:
    """Square, upright, baseline JPEG for the knob (runs in the executor)."""
    from PIL import Image, ImageOps  # noqa: PLC0415 - Pillow ships with HA core

    with Image.open(io.BytesIO(raw)) as image:
        image = ImageOps.exif_transpose(image)
        image = image.convert("RGB")
        image = ImageOps.fit(image, (PHOTO_SIZE, PHOTO_SIZE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        # Baseline (not progressive): the S3's JPEG decoder takes no other.
        image.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=False)
        return out.getvalue()


async def _read_limited(response: Any, limit: int) -> bytes:
    """The whole body, up to limit bytes.

    StreamReader.read(n) returns at most n bytes, often only the first
    chunk: photos arrived truncated ("image file is truncated").
    """
    data = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        data += chunk
        if len(data) > limit:
            raise HomeAssistantError("image too large")
    return bytes(data)


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def _fill(target: Path, written: int) -> None:
    """Fewer images than slots: repeat the first so no slot keeps an old one."""
    first = (target / "photo-0.jpg").read_bytes()
    for slot in range(written, PHOTO_COUNT):
        _write(target / f"photo-{slot}.jpg", first)


class PhotoSources:
    """Cached list of photo folders, shared by all knobs of one HA."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.sources: list[Source] = []
        self.updated = 0.0
        self.complete = True
        self.task: asyncio.Task | None = None
        self.listeners: list[Callable[[], None]] = []

    @property
    def fresh(self) -> bool:
        ttl = SOURCES_TTL if self.complete else PARTIAL_TTL
        return self.updated > 0 and time.monotonic() - self.updated < ttl

    def find(self, wanted: str) -> Source | None:
        return next((source for source in self.sources if source.id == wanted), None)

    @callback
    def refresh(self) -> None:
        """Start a background browse unless one runs or the cache is fresh."""
        if self.fresh or (self.task is not None and not self.task.done()):
            return
        self.task = self.hass.async_create_background_task(
            self._async_refresh(), "Browse PassionWave photo sources"
        )

    async def _async_refresh(self) -> None:
        try:
            found = await self.async_browse()
        except Exception as err:  # noqa: BLE001 - keep the old list
            _LOGGER.warning("PassionWave photo sources: browse failed: %s", err)
            found = None
        if found is not None:
            self.sources = found
            self.updated = time.monotonic()
        for listener in list(self.listeners):
            listener()

    async def async_browse(self) -> list[Source]:
        from homeassistant.components import media_source  # noqa: PLC0415

        async def browse(content_id: str | None) -> Any:
            return await asyncio.wait_for(
                media_source.async_browse_media(self.hass, content_id), BROWSE_TIMEOUT
            )

        top = await browse(None)
        queue: list[tuple[Any, str, int]] = []
        for root in getattr(top, "children", None) or []:
            if _root_key(root.media_content_id) not in SKIPPED_ROOTS and root.can_expand:
                queue.append((root, root.title, 1))
        sources: list[Source] = []
        browses = 0
        self.complete = True
        while queue and browses < MAX_BROWSES and len(sources) < MAX_SOURCES:
            node, root_title, depth = queue.pop(0)
            browses += 1
            try:
                folder = await browse(node.media_content_id)
            # Third-party sources fail in their own ways (an iCloud account still
            # logging in raised IndexError): one must not hide the others.
            except Exception as err:  # noqa: BLE001
                self.complete = False
                _LOGGER.debug("PassionWave photos: skipped %s (%s)", node.title, err)
                continue
            children = getattr(folder, "children", None) or []
            if any(_is_image(child) for child in children):
                sources.append(Source(
                    source_id(node.media_content_id), _title(root_title, node.title),
                    node.media_content_id,
                ))
            if depth < MAX_DEPTH:
                queue.extend(
                    (child, root_title, depth + 1)
                    for child in children
                    if child.can_expand and not _is_image(child)
                )
        return sources


class PhotoFrame:
    """Photos of one knob: chosen source, periodic render, answers to the S3."""

    def __init__(self, hass: HomeAssistant, entry: Any, sources: PhotoSources,
                 store: Store) -> None:
        self.hass = hass
        self.entry = entry
        self.sources = sources
        self.store = store
        self.selected: dict[str, Any] | None = None
        self.ready = False
        self.pending_seq: int | None = None
        self._unsubs: list[Callable[[], None]] = []
        self._lock = asyncio.Lock()

    async def async_start(self) -> None:
        stored = await self.store.async_load() or {}
        self.selected = stored.get(self.entry.entry_id)
        self.sources.listeners.append(self._sources_changed)
        self._unsubs.append(lambda: self.sources.listeners.remove(self._sources_changed))
        self._unsubs.append(async_track_time_interval(self.hass, self._tick, RENDER_INTERVAL))
        if self.selected:
            self.entry.async_create_background_task(
                self.hass, self.async_render(), "Render PassionWave photos"
            )

    @callback
    def async_stop(self) -> None:
        while self._unsubs:
            self._unsubs.pop()()

    @callback
    def _tick(self, _now: Any) -> None:
        if self.selected:
            self.hass.async_create_task(self.async_render(), "Render PassionWave photos")

    @callback
    def _sources_changed(self) -> None:
        if self.pending_seq is not None:
            seq, self.pending_seq = self.pending_seq, None
            self.hass.async_create_task(self.async_answer(seq), "Answer PassionWave photo sources")

    async def async_answer(self, seq: int) -> None:
        service = s3_action(self.hass, self.entry, SOURCES_ACTION)
        if service is None:
            return
        running = self.sources.task is not None and not self.sources.task.done()
        if running:  # answer again with the new list when the browse ends
            self.pending_seq = seq
        state = "ok" if self.sources.updated else ("loading" if running else "error")
        text = payload(seq, state, self.sources.sources, self.selected, self.ready)
        await self.hass.services.async_call("esphome", service, {"payload": text}, blocking=False)

    async def async_handle(self, kind: str, seq: int, ref: str) -> None:
        if kind == "F":
            source = self.sources.find(ref)
            if source is None:
                _LOGGER.debug("PassionWave photos %s: unknown source %s", seq, ref)
            else:
                self.selected = {"id": source.id, "title": source.title,
                                 "content_id": source.content_id}
                self.ready = False
                stored = await self.store.async_load() or {}
                stored[self.entry.entry_id] = self.selected
                await self.store.async_save(stored)
                self.hass.async_create_task(self.async_render(seq), "Render PassionWave photos")
        else:
            self.sources.refresh()
        await self.async_answer(seq)

    async def async_render(self, seq: int | None = None) -> None:
        """Pick, download and write three photos of the chosen source."""
        if not self.selected:
            return
        await self.async_send_base()
        async with self._lock:
            try:
                count = await self._async_render(self.selected["content_id"])
            except Exception as err:  # noqa: BLE001 - keep the previous photos
                _LOGGER.warning("PassionWave photos: %s", err)
                return
            self.ready = count > 0
            _LOGGER.debug("PassionWave photos: %d rendered for %s", count, self.entry.entry_id)
        if seq is not None:
            await self.async_answer(seq)

    async def async_send_base(self) -> None:
        """Tell the Bridge where Home Assistant serves the photo files.

        The Bridge otherwise uses http://homeassistant.local:8123, which does
        not resolve in every network (the files then never load).
        """
        from .broker import _bridge_action_name  # noqa: PLC0415 - import cycle

        try:
            base = get_url(self.hass, allow_external=False, prefer_external=False)
            service = _bridge_action_name(self.hass, self.entry, BASE_ACTION)
        except (NoURLAvailableError, HomeAssistantError) as err:
            _LOGGER.debug("PassionWave photos: no base for the Bridge (%s)", err)
            return
        if not self.hass.services.has_service("esphome", service):
            return  # Bridge offline or older firmware
        await self.hass.services.async_call(
            "esphome", service, {"url": base.rstrip("/")}, blocking=False
        )

    async def _async_render(self, content_id: str) -> int:
        from homeassistant.components import media_source  # noqa: PLC0415
        from homeassistant.components.media_player.browse_media import (  # noqa: PLC0415
            async_process_play_media_url,
        )

        folder = await asyncio.wait_for(
            media_source.async_browse_media(self.hass, content_id), BROWSE_TIMEOUT
        )
        images = [child for child in getattr(folder, "children", None) or [] if _is_image(child)]
        if not images:
            raise HomeAssistantError("the chosen photo source holds no images")
        session = async_get_clientsession(self.hass)
        target = photo_dir(self.hass, self.entry.entry_id)
        written = 0
        for image in random.sample(images, min(len(images), PHOTO_COUNT * 2)):
            if written == PHOTO_COUNT:
                break
            try:
                resolved = await media_source.async_resolve_media(
                    self.hass, image.media_content_id, None
                )
                url = async_process_play_media_url(self.hass, resolved.url)
                async with asyncio.timeout(60), session.get(url) as response:
                    response.raise_for_status()
                    raw = await _read_limited(response, MAX_DOWNLOAD)
                jpeg = await self.hass.async_add_executor_job(render_jpeg, raw)
            except Exception as err:  # noqa: BLE001 - try the next image
                _LOGGER.debug("PassionWave photos: skipped %s (%s)", image.title, err)
                continue
            await self.hass.async_add_executor_job(
                _write, target / f"photo-{written}.jpg", jpeg
            )
            written += 1
        if written:
            await self.hass.async_add_executor_job(_fill, target, written)
        return written


def frames(hass: HomeAssistant) -> dict[str, Any]:
    """Shared photo state: sources cache, store and one frame per entry."""
    data = hass.data.get(DATA_KEY)
    if data is None:
        data = hass.data[DATA_KEY] = {
            "sources": PhotoSources(hass),
            "store": Store(hass, STORE_VERSION, STORE_KEY),
            "frames": {},
        }
    return data


async def async_setup_entry(hass: HomeAssistant, entry: Any) -> PhotoFrame:
    data = frames(hass)
    frame = PhotoFrame(hass, entry, data["sources"], data["store"])
    data["frames"][entry.entry_id] = frame
    await frame.async_start()

    @callback
    def unload() -> None:
        frame.async_stop()
        data["frames"].pop(entry.entry_id, None)

    entry.async_on_unload(unload)
    return frame


async def async_handle_request(hass: HomeAssistant, entry: Any, kind: str, seq: int,
                               ref: str) -> None:
    frame = frames(hass)["frames"].get(entry.entry_id)
    if frame is None:
        frame = await async_setup_entry(hass, entry)
    await frame.async_handle(kind, seq, ref)
