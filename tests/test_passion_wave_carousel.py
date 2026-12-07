"""4.1 beta.3 cover carousel, Music Assistant route: queue windows and play."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.passion_wave import carousel


def test_parse_request():
    assert carousel.parse_request("w:7:-1:10") == ("w", 7, -1, 10, "")
    assert carousel.parse_request("w:8:40:99") == ("w", 8, 40, carousel.MAX_COUNT, "")
    assert carousel.parse_request("p:9:abc:def") == ("p", 9, 0, 0, "abc:def")
    for bad in ("", "x:1:2:3", "w:a:1:2", "w:1:2", "w:1:-2:5", "w:1:0:0", "p:1:", "p:x:abc"):
        assert carousel.parse_request(bad) is None, bad


class FakeQueues:
    def __init__(self, queue, items):
        self.queue = queue
        self.items = items
        self.played = []

    async def get_active_queue(self, player_id):
        assert player_id == "player-1"
        return self.queue

    def get(self, queue_id):
        return None

    async def get_queue_items(self, queue_id, limit=500, offset=0):
        assert queue_id == self.queue.queue_id
        return self.items[offset:offset + limit]

    async def play_index(self, queue_id, index):
        self.played.append((queue_id, index))


def make(queue, items, services_available=True):
    queues = FakeQueues(queue, items)
    mass = SimpleNamespace(
        player_queues=queues,
        players=SimpleNamespace(get=lambda _pid: None),
        get_media_item_image_url=lambda item, size=0: f"http://ma:8095/imageproxy?id={item.queue_item_id}&size={size}",
    )
    calls = []

    class Services:
        def has_service(self, domain, service):
            return services_available and (domain, service) == ("esphome", "passionwave_knob_pw_queue_window")

        async def async_call(self, domain, service, data, blocking=False):
            calls.append((domain, service, data))

    entries = {
        "s3": SimpleNamespace(data={"device_name": "passionwave-knob"}),
        "ma": SimpleNamespace(runtime_data=SimpleNamespace(mass=mass)),
    }
    hass = SimpleNamespace(services=Services(),
                           config_entries=SimpleNamespace(async_get_entry=lambda eid: entries.get(eid)))
    entry = SimpleNamespace(entry_id="e1", options={}, data={
        "s3_config_entry_id": "s3", "music_assistant_config_entry_id": "ma",
        "media_player": "media_player.kinderzimmer"})
    registry = SimpleNamespace(async_get=lambda eid: SimpleNamespace(platform="music_assistant", unique_id="player-1")
                               if eid == "media_player.kinderzimmer" else None)
    return hass, entry, queues, calls, registry


def item(i):
    return SimpleNamespace(
        queue_item_id=f"qi{i}", name=f"Fallback {i}",
        media_item=SimpleNamespace(name=f"Song {i}", artists=[SimpleNamespace(name="A"), SimpleNamespace(name="B")]))


QUEUE = SimpleNamespace(queue_id="q1", items=25, current_index=13)


def test_window_around_the_playing_track():
    hass, entry, _queues, calls, registry = make(QUEUE, [item(i) for i in range(25)])
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "w:3:-1:10"))
    assert len(calls) == 1
    domain, service, data = calls[0]
    assert (domain, service) == ("esphome", "passionwave_knob_pw_queue_window")
    window = json.loads(data["payload"])
    assert window["seq"] == 3 and window["queue"] == "q1"
    assert (window["current"], window["total"], window["start"]) == (13, 25, 10)
    assert [entry["r"] for entry in window["items"]] == [f"qi{i}" for i in range(10, 20)]
    assert window["items"][0] == {"t": "Song 10", "a": "A, B",
                                  "i": "http://ma:8095/imageproxy?id=qi10&size=256", "r": "qi10"}


def test_last_page_is_short():
    hass, entry, _queues, calls, registry = make(QUEUE, [item(i) for i in range(25)])
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "w:4:20:10"))
    window = json.loads(calls[0][2]["payload"])
    assert [entry["r"] for entry in window["items"]] == [f"qi{i}" for i in range(20, 25)]


def test_play_starts_the_queue_item():
    hass, entry, queues, calls, registry = make(QUEUE, [item(i) for i in range(25)])
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "p:5:qi17"))
    assert queues.played == [("q1", "qi17")]
    assert calls == []


def test_no_music_assistant_player_answers_an_empty_queue():
    hass, entry, _queues, calls, _registry = make(QUEUE, [])
    other = SimpleNamespace(async_get=lambda _eid: SimpleNamespace(platform="sonos", unique_id="x"))
    with patch.object(carousel.er, "async_get", return_value=other):
        asyncio.run(carousel.async_handle_request(hass, entry, "w:6:-1:10"))
    window = json.loads(calls[0][2]["payload"])
    assert (window["total"], window["items"], window["seq"]) == (0, [], 6)


def test_old_firmware_without_the_action_gets_no_answer():
    hass, entry, _queues, calls, registry = make(QUEUE, [item(0)], services_available=False)
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "w:1:0:10"))
    assert calls == []


def test_weserv_thumbnail_size_is_repaired():
    broken = "https://images.weserv.nl/?url=https%3A//i.scdn.co/image/x&w=$256&h=$256&fit=cover&a=attention"
    assert carousel._thumb(broken) == (
        "https://images.weserv.nl/?url=https%3A//i.scdn.co/image/x&w=256&h=256&fit=cover&a=attention")
    proxy = "http://ma:8095/imageproxy/abc?size=256"
    assert carousel._thumb(proxy) == proxy


def test_play_without_player_raises():
    hass, entry, _queues, _calls, _registry = make(QUEUE, [])
    missing = SimpleNamespace(async_get=lambda _eid: None)
    with patch.object(carousel.er, "async_get", return_value=missing), pytest.raises(HomeAssistantError):
        asyncio.run(carousel.async_play(hass, entry, "qi1"))
