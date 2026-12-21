"""Playback completion must preserve the identity issued by the display."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.passion_wave import broker
from custom_components.passion_wave.const import CONF_MEDIA_PLAYER
from custom_components.passion_wave.media import LatestPlaybackQueue


@pytest.mark.parametrize(
    ("request_id", "action", "extra"),
    [
        (0, "passion_wave_complete_media", {}),
        (463, "passion_wave_complete_media_request", {"request": 463}),
    ],
)
def test_playback_completion_uses_the_matching_firmware_action(request_id, action, extra):
    """Old endpoints keep their original action and new requests echo their ID."""
    command = LatestPlaybackQueue().submit(
        kind=5, index=2, media_id="library://track/12", media_type="track",
        request=request_id,
    )
    hass, entry = object(), object()
    with patch.object(broker, "_async_send_to_bridge", new_callable=AsyncMock) as send:
        asyncio.run(broker._async_complete_media(hass, entry, command, 5))
    send.assert_awaited_once_with(
        hass, entry, action, {"kind": 5, "index": 2, "result": 5, **extra}
    )


def _play(attributes, refuse=()):
    calls = []

    async def async_call(domain, service, data, blocking=False):
        calls.append((service, {k: v for k, v in data.items() if k in ("shuffle", "repeat")}))
        if service in refuse:
            raise HomeAssistantError("dynamic queue")

    player = "media_player.living_room"
    hass = SimpleNamespace(
        services=SimpleNamespace(async_call=async_call),
        states={player: State(player, "playing", attributes)},
    )
    entry = SimpleNamespace(options={}, data={CONF_MEDIA_PLAYER: player})
    queue = LatestPlaybackQueue()
    command = queue.submit(kind=1, index=0, media_id="library://playlist/1", media_type="playlist")
    done = asyncio.run(broker._async_execute_playback(hass, entry, SimpleNamespace(queue=queue), command))
    assert done is True
    return calls


def test_a_new_playlist_starts_in_order_and_does_not_repeat_its_first_title():
    """PW-MEDIA-014: Music Assistant keeps both modes of the previous queue."""
    assert _play({"shuffle": True, "repeat": "one"}) == [
        ("shuffle_set", {"shuffle": False}), ("repeat_set", {"repeat": "off"}), ("play_media", {}),
    ]


def test_repeat_all_stays_and_nothing_is_sent_without_need():
    assert _play({"shuffle": False, "repeat": "all"}) == [("play_media", {})]
    assert _play({}) == [("play_media", {})]


def test_a_refused_mode_never_stops_the_playback():
    calls = _play({"shuffle": True, "repeat": "one"}, refuse=("shuffle_set", "repeat_set"))
    assert calls[-1] == ("play_media", {})
