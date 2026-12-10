"""beta.7: the knob shows the native player when Music Assistant's player is stale.

Found 10.12.2026: Music Assistant 2.10.15 left every player at "idle" with
the first title ("Das Polizeiboot") while the Sonos played the queue on
("Wackelkontakt"). The knob showed Play instead of Pause and the old title.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import asyncio

from homeassistant.core import State

from custom_components.passion_wave import broker
from custom_components.passion_wave.const import CONF_MEDIA_PLAYER

UID = "RINCON_C43875C917BC01400"


def registry(*entries):
    by_id = {e.entity_id: e for e in entries}
    return SimpleNamespace(entities=SimpleNamespace(values=lambda: list(by_id.values())), async_get=by_id.get)


def reg(entity_id, platform, unique_id=UID, disabled_by=None):
    return SimpleNamespace(entity_id=entity_id, domain=entity_id.split(".")[0], platform=platform,
                           unique_id=unique_id, disabled_by=disabled_by)


MA = reg("media_player.roam_2", "music_assistant")
SONOS = reg("media_player.unnamed_room", "sonos")
OTHER = reg("media_player.kitchen", "sonos", unique_id="RINCON_OTHER")
OFF = reg("media_player.old_twin", "sonos", disabled_by="user")


def hass_with(*states):
    return SimpleNamespace(
        states={s.entity_id: s for s in states},
        services=SimpleNamespace(has_service=Mock(side_effect=lambda _d, name: "orbit" not in name),
                                 async_call=AsyncMock()),
    )


def snapshot(hass):
    entry = SimpleNamespace(options={}, data={CONF_MEDIA_PLAYER: MA.entity_id})
    with patch.object(broker.er, "async_get", return_value=registry(MA, SONOS, OTHER, OFF)), \
         patch.object(broker, "_bridge_action_name", side_effect=lambda _h, _e, action: action):
        asyncio.run(broker.async_sync_runtime_state(hass, entry, 1, 1))
    (_, _, data), _ = hass.services.async_call.await_args
    return json.loads(data["payload"])


STALE_MA = State(MA.entity_id, "idle", {"media_title": "Das Polizeiboot", "volume_level": 0.16})


def test_twins_are_the_same_speaker_on_another_platform():
    with patch.object(broker.er, "async_get", return_value=registry(MA, SONOS, OTHER, OFF)):
        assert broker.media_twins(None, MA.entity_id) == [SONOS.entity_id]
        assert broker.media_twins(None, SONOS.entity_id) == []  # only Music Assistant players
        assert broker.media_twins(None, "media_player.unknown") == []


def test_stale_music_assistant_player_shows_the_playing_speaker():
    playing = State(SONOS.entity_id, "playing", {"media_title": "Wackelkontakt", "media_artist": "Oimara",
                                                 "media_position": 12, "media_duration": 172,
                                                 "volume_level": 0.16})
    payload = snapshot(hass_with(STALE_MA, playing))
    assert (payload["state"], payload["title"], payload["artist"]) == (3, "Wackelkontakt", "Oimara")
    assert payload["duration"] == 172


def test_paused_speaker_shows_pause():
    paused = State(SONOS.entity_id, "paused", {"media_title": "Wackelkontakt", "volume_level": 0.16})
    assert snapshot(hass_with(STALE_MA, paused))["state"] == 2


def test_idle_speaker_keeps_the_music_assistant_player():
    idle = State(SONOS.entity_id, "idle", {"media_title": "TV"})
    payload = snapshot(hass_with(STALE_MA, idle))
    assert (payload["state"], payload["title"]) == (1, "Das Polizeiboot")


def test_a_playing_music_assistant_player_wins():
    live = State(MA.entity_id, "playing", {"media_title": "Live", "volume_level": 0.2})
    other = State(SONOS.entity_id, "playing", {"media_title": "Stale native"})
    assert snapshot(hass_with(live, other))["title"] == "Live"
