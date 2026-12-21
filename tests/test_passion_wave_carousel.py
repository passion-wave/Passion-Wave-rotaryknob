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


STATIONS = [
    {"name": "Beats Radio", "uri": "library://radio/22", "media_type": "radio"},
    {"name": "CHILLOUT ANTENNE", "uri": "library://radio/20", "media_type": "radio"},
    {"name": "ENERGY München", "uri": "library://radio/17", "media_type": "radio"},
]


def _image_url(item, size=0):
    ref = getattr(item, "queue_item_id", None) or getattr(item, "uri", "")
    if str(ref).startswith("library://radio/17"):
        return f"https://images.weserv.nl/?url=http%3A//logo/energy.png&w=${size}&h=${size}&fit=cover&a=attention"
    return f"http://ma:8095/imageproxy?id={ref}&size={size}"


@pytest.fixture(autouse=True)
def _fresh_catalog_cache():
    carousel._catalog_cache.clear()
    carousel._starts.clear()
    yield
    carousel._catalog_cache.clear()
    carousel._starts.clear()


def make(queue, items, services_available=True):
    queues = FakeQueues(queue, items)

    async def get_item_by_uri(uri):
        return SimpleNamespace(uri=uri, media_type="radio")

    mass = SimpleNamespace(
        player_queues=queues,
        players=SimpleNamespace(get=lambda _pid: None),
        music=SimpleNamespace(get_item_by_uri=get_item_by_uri),
        get_media_item_image_url=_image_url,
    )
    calls = []

    class Services:
        def has_service(self, domain, service):
            return services_available and (domain, service) == ("esphome", "passionwave_knob_pw_queue_window")

        async def async_call(self, domain, service, data, blocking=False, return_response=False):
            calls.append((domain, service, data))
            if (domain, service) == ("passion_wave", "get_library"):
                assert data["media_type"] == "radio" and data["config_entry_id"] == "e1"
                return {"items": list(STATIONS), "total": len(STATIONS)}
            return None

    entries = {
        "s3": SimpleNamespace(data={"device_name": "passionwave-knob"}),
        "ma": SimpleNamespace(runtime_data=SimpleNamespace(mass=mass)),
    }
    hass = SimpleNamespace(services=Services(), states={},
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
                                  "i": "http://ma:8095/imageproxy?id=qi10&size=256&fmt=jpg", "r": "qi10"}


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


def test_cover_urls_are_small_jpegs():
    broken = "https://images.weserv.nl/?url=https%3A//i.scdn.co/image/x&w=$256&h=$256&fit=cover&a=attention"
    assert carousel._thumb(broken) == (
        "https://images.weserv.nl/?url=https%3A//i.scdn.co/image/x&w=256&h=256&fit=cover&a=attention&output=jpg")
    assert carousel._thumb("http://ma:8095/imageproxy/abc?size=256") == "http://ma:8095/imageproxy/abc?size=256&fmt=jpg"
    assert carousel._thumb("http://ma:8095/imageproxy/abc?size=256&fmt=png") == "http://ma:8095/imageproxy/abc?size=256&fmt=png"
    assert carousel._thumb("http://speaker:1400/getaa?s=1") == "http://speaker:1400/getaa?s=1"


RADIO_QUEUE = SimpleNamespace(
    queue_id="q1", items=1, current_index=0,
    current_item=SimpleNamespace(media_item=SimpleNamespace(uri="library://radio/20", media_type="radio")))


def test_single_station_pages_through_the_radio_list():
    hass, entry, _queues, calls, registry = make(RADIO_QUEUE, [])
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "w:8:-1:10"))
    window = json.loads(calls[-1][2]["payload"])
    assert (window["queue"], window["current"], window["total"], window["start"]) == ("radio", 1, 3, 0)
    assert [item["r"] for item in window["items"]] == [station["uri"] for station in STATIONS]
    assert window["items"][2] == {
        "t": "ENERGY München", "a": "",
        "i": "https://images.weserv.nl/?url=http%3A//logo/energy.png&w=256&h=256&fit=cover&a=attention&output=jpg",
        "r": "library://radio/17"}


def test_station_not_in_the_list_keeps_the_queue():
    other = SimpleNamespace(
        queue_id="q1", items=1, current_index=0,
        current_item=SimpleNamespace(media_item=SimpleNamespace(uri="tunein://radio/s1", media_type="radio")))
    hass, entry, _queues, calls, registry = make(other, [item(0)])
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "w:9:-1:10"))
    window = json.loads(calls[-1][2]["payload"])
    assert (window["queue"], window["total"]) == ("q1", 1)


def test_tap_on_a_station_starts_it_like_the_knob_list():
    hass, entry, queues, calls, registry = make(RADIO_QUEUE, [])
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "p:4:library://radio/17"))
    assert calls[-1] == ("music_assistant", "play_media", {
        "entity_id": "media_player.kinderzimmer", "media_id": "library://radio/17",
        "media_type": "radio", "enqueue": "replace"})
    assert queues.played == []


def test_station_outside_the_list_is_refused():
    hass, entry, _queues, calls, registry = make(RADIO_QUEUE, [])
    with patch.object(carousel.er, "async_get", return_value=registry), pytest.raises(HomeAssistantError):
        asyncio.run(carousel.async_play(hass, entry, "tunein://radio/s999"))
    assert not any(call[:2] == ("music_assistant", "play_media") for call in calls)


def test_play_without_player_raises():
    hass, entry, _queues, _calls, _registry = make(QUEUE, [])
    missing = SimpleNamespace(async_get=lambda _eid: None)
    with patch.object(carousel.er, "async_get", return_value=missing), pytest.raises(HomeAssistantError):
        asyncio.run(carousel.async_play(hass, entry, "qi1"))


# beta.5 (test 3): the knob list is the 4.1 catalog; the Bridge indexes the HA
# library, so "Kontor Sunset Chill 2027" played another entry at index 0. The
# knob now asks for the catalog entry by its ID ("c:" request).
SUNSET = {"id": "spotify:playlist:5MlpM2zWEsKkzR3NMmjojt", "kind": "playlist",
          "title": "Kontor Sunset Chill 2027"}


def test_parse_catalog_request():
    assert carousel.parse_request("c:3:spotify:playlist:5MlpM2zWEsKkzR3NMmjojt") == (
        "c", 3, 0, 0, "spotify:playlist:5MlpM2zWEsKkzR3NMmjojt")
    assert carousel.parse_request("c:3:") is None


def test_catalog_targets():
    assert carousel.catalog_target(SUNSET) == ("spotify:playlist:5MlpM2zWEsKkzR3NMmjojt", "playlist")
    assert carousel.catalog_target({"id": "spotify:album:5MlpM2zWEsKkzR3NMmjojt", "kind": "playlist"}) == (
        "spotify:album:5MlpM2zWEsKkzR3NMmjojt", "album")
    assert carousel.catalog_target({"id": "radio:url:0123456789abcdef", "kind": "radio",
                                    "stream": "https://example.org/live.mp3"}) == (
        "https://example.org/live.mp3", "radio")
    assert carousel.catalog_target({"id": "ma:library://podcast/4", "kind": "podcast"}) == (
        "library://podcast/4", "podcast")
    # Sonos-only entry (routes 1) never plays through Music Assistant.
    assert carousel.catalog_target({**SUNSET, "routes": 1}) is None


def test_catalog_request_plays_the_entry_by_id():
    hass, entry, queues, calls, registry = make(QUEUE, [])

    async def export(_hass, _entry):
        return {"mode": "music_assistant", "items": [SUNSET]}

    with patch.object(carousel.er, "async_get", return_value=registry), \
            patch.object(carousel, "async_export", export):
        asyncio.run(carousel.async_handle_request(hass, entry, "c:1:" + SUNSET["id"]))
        with pytest.raises(HomeAssistantError):
            asyncio.run(carousel.async_play_catalog(hass, entry, "spotify:playlist:0000000000000000000000"))
    assert calls[-1] == ("music_assistant", "play_media", {
        "entity_id": "media_player.kinderzimmer", "media_id": SUNSET["id"],
        "media_type": "playlist", "enqueue": "replace"})
    assert queues.played == []


# beta.7 (2026-12-10): after "Kontor Sunset Chill" started from the catalog
# the picker stayed open and the titles stayed at "Wird geladen": nothing
# answered the start, and the titles were asked from the Bridge at the
# catalog index. Home Assistant now answers with pw_picker_titles.
def _with_titles_action(hass):
    hass.services.has_service = lambda domain, service: domain == "esphome" and service in (
        "passionwave_knob_pw_queue_window", "passionwave_knob_pw_picker_titles")
    return hass


def _titles_answers(calls):
    return [json.loads(data["payload"]) for domain, service, data in calls
            if (domain, service) == ("esphome", "passionwave_knob_pw_picker_titles")]


def test_parse_title_page_request():
    assert carousel.parse_request("W:4:20:20") == ("W", 4, 20, 20, "")
    assert carousel.parse_request("W:4:0:99") == ("W", 4, 0, carousel.MAX_COUNT, "")
    assert carousel.parse_request("W:4:-1:20") is None  # titles start at a real index


def test_catalog_start_answers_with_the_first_titles():
    items = [item(i) for i in range(25)]
    hass, entry, queues, calls, registry = make(QUEUE, items)
    _with_titles_action(hass)

    async def export(_hass, _entry):
        return {"mode": "music_assistant", "items": [SUNSET]}

    with patch.object(carousel.er, "async_get", return_value=registry), \
            patch.object(carousel, "async_export", export):
        asyncio.run(carousel.async_handle_request(hass, entry, "c:5:" + SUNSET["id"]))
    [answer] = _titles_answers(calls)
    assert answer["req"] == "c5" and answer["ok"] is True
    assert answer["start"] == 0 and answer["total"] == 25 and len(answer["items"]) == carousel.MAX_COUNT
    assert answer["items"][0] == {"t": "Song 0", "a": "A, B", "r": "qi0"}  # no cover: text only


def test_failed_catalog_start_answers_with_an_error():
    hass, entry, queues, calls, registry = make(QUEUE, [])
    _with_titles_action(hass)

    async def export(_hass, _entry):
        return {"mode": "music_assistant", "items": []}

    with patch.object(carousel.er, "async_get", return_value=registry), \
            patch.object(carousel, "async_export", export), pytest.raises(HomeAssistantError):
        asyncio.run(carousel.async_handle_request(hass, entry, "c:6:" + SUNSET["id"]))
    [answer] = _titles_answers(calls)
    assert answer["req"] == "c6" and "error" in answer and "ok" not in answer


def test_radio_start_answers_without_titles():
    hass, entry, queues, calls, registry = make(QUEUE, [item(0)])
    _with_titles_action(hass)
    station = {"id": "radio:url:0123456789abcdef", "kind": "radio", "title": "Live",
               "stream": "https://example.org/live.mp3"}

    async def export(_hass, _entry):
        return {"mode": "music_assistant", "items": [station]}

    with patch.object(carousel.er, "async_get", return_value=registry), \
            patch.object(carousel, "async_export", export):
        asyncio.run(carousel.async_handle_request(hass, entry, "c:7:" + station["id"]))
    [answer] = _titles_answers(calls)
    assert answer == {"req": "c7", "ok": True}


def test_title_page_continues_the_queue():
    items = [item(i) for i in range(25)]
    hass, entry, queues, calls, registry = make(QUEUE, items)
    _with_titles_action(hass)
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "W:8:20:20"))
    [answer] = _titles_answers(calls)
    assert answer["req"] == "W8" and answer["start"] == 20 and answer["total"] == 25
    assert [i["r"] for i in answer["items"]] == ["qi20", "qi21", "qi22", "qi23", "qi24"]


def test_title_page_without_player_answers_an_error():
    hass, entry, queues, calls, registry = make(QUEUE, [])
    _with_titles_action(hass)
    with patch.object(carousel.er, "async_get", return_value=SimpleNamespace(async_get=lambda _eid: None)):
        asyncio.run(carousel.async_handle_request(hass, entry, "W:9:0:20"))
    [answer] = _titles_answers(calls)
    assert answer["req"] == "W9" and "error" in answer


def test_tapped_title_starts_the_queue_item():
    hass, entry, queues, calls, registry = make(QUEUE, [item(0)])
    with patch.object(carousel.er, "async_get", return_value=registry):
        asyncio.run(carousel.async_handle_request(hass, entry, "p:10:qi3"))
    assert queues.played == [("q1", "qi3")]


def test_catalog_start_resets_the_modes_of_the_previous_queue():
    """PW-MEDIA-014: a left-over "repeat title" repeated the first one forever."""
    hass, entry, _queues, calls, registry = make(QUEUE, [])
    hass.states["media_player.kinderzimmer"] = SimpleNamespace(attributes={"shuffle": True, "repeat": "one"})

    async def export(_hass, _entry):
        return {"mode": "music_assistant", "items": [SUNSET]}

    with patch.object(carousel.er, "async_get", return_value=registry), \
            patch.object(carousel, "async_export", export):
        asyncio.run(carousel.async_play_catalog(hass, entry, SUNSET["id"]))
    services = [c[1] for c in calls]
    assert services.index("shuffle_set") < services.index("repeat_set") < services.index("play_media")


# beta.7 (2026-12-10): reading the catalog from the S3 before every start took
# up to 3 s (c:4 at 20:34:47, Music Assistant asked at 20:34:50).
def test_catalog_start_reads_the_knob_catalog_once():
    hass, entry, queues, calls, registry = make(QUEUE, [])
    exports = []
    other = {**SUNSET, "id": "spotify:playlist:4qfIDDItu9xWo8LsrqOAca"}
    catalog_items = [SUNSET]

    async def export(_hass, _entry):
        exports.append(1)
        return {"mode": "music_assistant", "items": list(catalog_items)}

    with patch.object(carousel.er, "async_get", return_value=registry), \
            patch.object(carousel, "async_export", export):
        asyncio.run(carousel.async_play_catalog(hass, entry, SUNSET["id"]))
        asyncio.run(carousel.async_play_catalog(hass, entry, SUNSET["id"]))
        assert len(exports) == 1
        catalog_items.append(other)  # added on the knob: not in the copy yet
        asyncio.run(carousel.async_play_catalog(hass, entry, other["id"]))
        assert len(exports) == 2
        with pytest.raises(HomeAssistantError):  # unknown entries never play
            asyncio.run(carousel.async_play_catalog(hass, entry, "spotify:playlist:0000000000000000000000"))


# beta.14 (PW-MEDIA-013): Spotify throttled Music Assistant for minutes; the
# knob gave no reason and every tap sent one more play request.
def test_second_tap_joins_the_pending_start():
    hass, entry, queues, calls, registry = make(QUEUE, [item(0)])
    _with_titles_action(hass)

    async def scenario():
        release = asyncio.Event()
        plays = []

        async def play(_hass, _entry, content_id):
            plays.append(content_id)
            await release.wait()
            return SUNSET

        with patch.object(carousel.er, "async_get", return_value=registry), \
                patch.object(carousel, "async_play_catalog", play):
            first = asyncio.create_task(carousel.async_handle_request(hass, entry, "c:1:" + SUNSET["id"]))
            second = asyncio.create_task(carousel.async_handle_request(hass, entry, "c:2:" + SUNSET["id"]))
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            release.set()
            await asyncio.gather(first, second)
            assert plays == [SUNSET["id"]]
            assert carousel._starts == {}
            await carousel.async_handle_request(hass, entry, "c:3:" + SUNSET["id"])
            assert len(plays) == 2  # a finished start does not block the next one

    asyncio.run(scenario())
    assert [a["req"] for a in _titles_answers(calls) if a.get("ok")] == ["c1", "c2", "c3"]


def test_slow_start_is_answered_before_the_knob_gives_up():
    assert carousel.START_ANSWER_SECONDS < 32
    hass, entry, queues, calls, registry = make(QUEUE, [])
    _with_titles_action(hass)

    async def scenario():
        release = asyncio.Event()

        async def play(_hass, _entry, _content_id):
            await release.wait()
            return SUNSET

        with patch.object(carousel, "async_play_catalog", play), \
                patch.object(carousel, "START_ANSWER_SECONDS", 0.01):
            with pytest.raises(HomeAssistantError):
                await carousel.async_handle_request(hass, entry, "c:1:" + SUNSET["id"])
            assert len(carousel._starts) == 1  # goes on: no second request to Spotify
            release.set()
            await asyncio.sleep(0.01)
            assert carousel._starts == {}

    asyncio.run(scenario())
    [answer] = _titles_answers(calls)
    assert answer["req"] == "c1" and answer["reason"] == "slow"


def test_throttled_start_names_the_reason():
    hass, entry, queues, calls, registry = make(QUEUE, [])
    _with_titles_action(hass)

    async def play(_hass, _entry, _content_id):
        raise HomeAssistantError("Spotify rate limited the shared client (asked to wait 70 seconds)")

    with patch.object(carousel, "async_play_catalog", play), pytest.raises(HomeAssistantError):
        asyncio.run(carousel.async_handle_request(hass, entry, "c:1:" + SUNSET["id"]))
    [answer] = _titles_answers(calls)
    assert answer["reason"] == "throttled"
    assert carousel.failure_reason(HomeAssistantError("The entry is not in the knob catalog")) == ""
