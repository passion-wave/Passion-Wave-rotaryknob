"""beta.6 photos from a Home Assistant media source (backlog 10)."""

import asyncio
import io
import json
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from custom_components.passion_wave import carousel, photos


def node(content_id, title, *, expand=False, image=False):
    return SimpleNamespace(
        media_content_id=content_id, title=title, can_expand=expand,
        media_class="image" if image else "directory",
        media_content_type="image/jpeg" if image else "album", children=[],
    )


ROOT = SimpleNamespace(children=[
    node("media-source://icloud", "iCloud", expand=True),
    node("media-source://camera", "Camera", expand=True),
    node("media-source://image", "Image", expand=True),
    node("media-source://radio_browser", "Radio Browser", expand=True),
    node("media-source://media_source", "My media", expand=True),
])
TREE = {
    "media-source://icloud": [node("media-source://icloud/acc", "account@example.org", expand=True)],
    "media-source://icloud/acc": [node("media-source://icloud/acc/shared", "Shared Streams", expand=True)],
    "media-source://icloud/acc/shared": [
        node("media-source://icloud/acc/shared/familie", "Familie", expand=True),
        node("media-source://icloud/acc/shared/slow", "Langsam", expand=True),
    ],
    "media-source://icloud/acc/shared/familie": [
        node(f"media-source://icloud/acc/shared/familie/{i}", f"IMG_{i}", image=True) for i in range(5)
    ],
    "media-source://media_source": [node("media-source://media_source/local/.", "local", expand=True)],
    "media-source://media_source/local/.": [node("media-source://media_source/local/a.mp3", "a.mp3")],
}


async def fake_browse(_hass, content_id):
    if content_id is None:
        return ROOT
    if content_id.endswith("/slow"):
        raise TimeoutError
    assert content_id not in ("media-source://camera", "media-source://image",
                              "media-source://radio_browser"), content_id
    return SimpleNamespace(children=TREE.get(content_id, []))


def test_parse_photo_requests():
    assert carousel.parse_request("f:3") == ("f", 3, 0, 0, "")
    assert carousel.parse_request("F:4:ab12cd34ef") == ("F", 4, 0, 0, "ab12cd34ef")
    for bad in ("f:", "f:x", "F:1:", "F:x:abc", "f:1:2:3"):
        assert carousel.parse_request(bad) is None, bad


def test_albums_with_images_become_sources_and_other_roots_are_skipped():
    sources = photos.PhotoSources(SimpleNamespace())
    with patch("homeassistant.components.media_source.async_browse_media", fake_browse):
        found = asyncio.run(sources.async_browse())
    assert [(s.title, s.content_id) for s in found] == [
        ("iCloud · Familie", "media-source://icloud/acc/shared/familie"),
    ]
    assert found[0].id == photos.source_id("media-source://icloud/acc/shared/familie")
    assert len(found[0].id) == 10


def test_a_list_with_unreadable_folders_is_kept_only_briefly():
    """Right after an HA restart iCloud may not answer yet: retry soon."""
    sources = photos.PhotoSources(SimpleNamespace())
    with patch("homeassistant.components.media_source.async_browse_media", fake_browse):
        asyncio.run(sources.async_browse())  # "Langsam" times out
    assert sources.complete is False
    # Fixed clock: right after the Docker VM starts, monotonic() is below
    # PARTIAL_TTL, so "now - PARTIAL_TTL - 1" was <= 0 (= never loaded) and
    # the complete list looked stale too (failed once on 12.12.2026).
    with patch.object(photos.time, "monotonic", return_value=10_000.0):
        sources.updated = 10_000.0 - photos.PARTIAL_TTL - 1
        assert not sources.fresh
        sources.complete = True
        assert sources.fresh  # a complete list stays for SOURCES_TTL


def test_a_broken_source_does_not_hide_the_others():
    async def browse(hass, content_id):
        if content_id == "media-source://media_source":
            raise IndexError("list index out of range")
        return await fake_browse(hass, content_id)

    sources = photos.PhotoSources(SimpleNamespace())
    with patch("homeassistant.components.media_source.async_browse_media", browse):
        found = asyncio.run(sources.async_browse())
    assert [s.title for s in found] == ["iCloud · Familie"]
    assert sources.complete is False


def test_payload_stays_below_the_s3_limit():
    many = [photos.Source(f"{i:010d}", "Album " + "x" * 50, f"media-source://x/{i}") for i in range(40)]
    text = photos.payload(7, "ok", many, {"id": "0000000001", "title": "Album"}, True)
    data = json.loads(text)
    assert len(text.encode()) <= photos.PAYLOAD_LIMIT
    assert data["seq"] == 7 and data["selected"] == "0000000001" and data["ready"] is True
    assert 0 < len(data["items"]) <= 40
    assert set(data["items"][0]) == {"i", "t"}


def test_render_makes_an_upright_square_baseline_jpeg():
    source = Image.new("RGB", (1200, 800), (200, 30, 30))
    raw = io.BytesIO()
    source.save(raw, "JPEG", progressive=True)
    out = photos.render_jpeg(raw.getvalue())
    with Image.open(io.BytesIO(out)) as image:
        assert image.size == (photos.PHOTO_SIZE, photos.PHOTO_SIZE)
        assert image.format == "JPEG"
        assert not image.info.get("progressive") and not image.info.get("progression")
    assert len(out) < 120_000


class FakeStore:
    def __init__(self):
        self.data = {}

    async def async_load(self):
        return dict(self.data)

    async def async_save(self, data):
        self.data = dict(data)


def frame_with_calls(sources_list):
    calls = []

    class Services:
        def has_service(self, domain, service):
            return (domain, service) == ("esphome", "passionwave_knob_pw_photo_sources")

        async def async_call(self, domain, service, data, blocking=False):
            calls.append(json.loads(data["payload"]))

    created = []
    hass = SimpleNamespace(
        services=Services(),
        config_entries=SimpleNamespace(
            async_get_entry=lambda eid: SimpleNamespace(data={"device_name": "passionwave-knob"})),
        async_create_task=lambda coro, name=None: created.append(coro),
    )
    entry = SimpleNamespace(entry_id="E1", options={}, data={"s3_config_entry_id": "s3"})
    sources = photos.PhotoSources(hass)
    sources.sources = sources_list
    sources.updated = 1.0
    return photos.PhotoFrame(hass, entry, sources, FakeStore()), calls, created


FAMILIE = photos.Source("f1f1f1f1f1", "iCloud · Familie", "media-source://icloud/acc/shared/familie")


def test_list_answers_with_the_cached_sources():
    frame, calls, _ = frame_with_calls([FAMILIE])
    with patch.object(frame.sources, "refresh"):
        asyncio.run(frame.async_handle("f", 9, ""))
    assert calls == [{"seq": 9, "state": "ok", "selected": "", "title": "", "ready": False,
                      "items": [{"i": "f1f1f1f1f1", "t": "iCloud · Familie"}]}]


def test_choosing_a_source_is_stored_and_renders():
    frame, calls, created = frame_with_calls([FAMILIE])
    asyncio.run(frame.async_handle("F", 10, "f1f1f1f1f1"))
    assert frame.store.data["E1"]["content_id"] == FAMILIE.content_id
    assert calls[-1]["selected"] == "f1f1f1f1f1" and calls[-1]["title"] == "iCloud · Familie"
    assert len(created) == 1  # the render task
    created[0].close()


def test_unknown_source_keeps_the_previous_choice():
    frame, calls, created = frame_with_calls([FAMILIE])
    frame.selected = {"id": "f1f1f1f1f1", "title": "iCloud · Familie", "content_id": FAMILIE.content_id}
    asyncio.run(frame.async_handle("F", 11, "0000000000"))
    assert frame.selected["id"] == "f1f1f1f1f1" and created == []
    assert calls[-1]["selected"] == "f1f1f1f1f1"


def test_answer_waits_for_a_running_browse():
    frame, calls, _ = frame_with_calls([])
    frame.sources.updated = 0.0

    async def run():
        frame.sources.task = asyncio.get_running_loop().create_future()
        await frame.async_answer(12)
        assert calls[-1]["state"] == "loading" and frame.pending_seq == 12

    asyncio.run(run())


def test_photo_folder_is_per_knob():
    hass = SimpleNamespace(config=SimpleNamespace(path=lambda *parts: "/config/" + "/".join(parts)))
    assert str(photos.photo_dir(hass, "01M96H2M84SFVS3698731YXG6K")) == (
        "/config/www/passion-wave/photos/01M96H2M84SFVS3698731YXG6K"
    )


def test_render_tells_the_bridge_where_home_assistant_is():
    """homeassistant.local did not resolve on the owner's network."""
    calls = []

    class Services:
        def has_service(self, domain, service):
            return (domain, service) == ("esphome", "passionwave_bridge_pw_photo_base")

        async def async_call(self, domain, service, data, blocking=False):
            calls.append((service, data))

    hass = SimpleNamespace(services=Services())
    frame = photos.PhotoFrame(hass, SimpleNamespace(entry_id="E1"), None, FakeStore())
    with patch.object(photos, "get_url", return_value="http://192.168.2.100:8123/"), \
         patch("custom_components.passion_wave.broker._bridge_action_name",
               return_value="passionwave_bridge_pw_photo_base"):
        asyncio.run(frame.async_send_base())
    assert calls == [("passionwave_bridge_pw_photo_base", {"url": "http://192.168.2.100:8123"})]

    calls.clear()  # older Bridge firmware without the action: nothing is sent
    with patch.object(photos, "get_url", return_value="http://192.168.2.100:8123"), \
         patch("custom_components.passion_wave.broker._bridge_action_name",
               return_value="passionwave_bridge_old"):
        asyncio.run(frame.async_send_base())
    assert calls == []


def test_download_reads_the_whole_body():
    """read(n) returned only the first chunk: photos arrived truncated."""
    class Content:
        def __init__(self, chunks):
            self.chunks = chunks

        async def iter_chunked(self, _size):
            for chunk in self.chunks:
                yield chunk

        async def read(self, _n=-1):  # the old call: first chunk only
            return self.chunks[0]

    body = asyncio.run(photos._read_limited(SimpleNamespace(content=Content([b"a" * 10, b"b" * 5])), 100))
    assert body == b"a" * 10 + b"b" * 5
    try:
        asyncio.run(photos._read_limited(SimpleNamespace(content=Content([b"a" * 60, b"b" * 60])), 100))
    except photos.HomeAssistantError:
        pass
    else:
        raise AssertionError("no size limit")
