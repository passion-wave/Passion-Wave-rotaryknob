"""Regression tests for the V3 and Orbit transport boundary."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import yaml

from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError

from custom_components.passion_wave import broker
from custom_components.passion_wave.const import CONF_MEDIA_PLAYER, LIGHT_SLOT_KEYS


def test_buddy_volume_limits_are_persistent_device_settings():
    source = Path(__file__).resolve().parents[1] / "esphome/rotaryknob-s3-ui-core.yaml"
    numbers = {
        number["id"]: number
        for number in yaml.load(source.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)["number"]
    }
    for kind, default in (("day", "50"), ("night", "30")):
        setting = numbers[f"orbit_buddy_{kind}_volume_limit"]
        assert setting["entity_category"] == "config"
        assert (setting["min_value"], setting["max_value"]) == ("0", "100")
        assert setting["initial_value"] == default
        assert setting["restore_value"] == "true"


class OrbitBridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.light = State(
            "light.fixture",
            "on",
            {
                "brightness": 128,
                "supported_color_modes": ["color_temp", "xy"],
                "min_color_temp_kelvin": 2000,
                "max_color_temp_kelvin": 6500,
                "color_temp_kelvin": 3000,
            },
        )
        self.media = State(
            "media_player.fixture", "playing", {"media_title": "Fixture", "volume_level": 0.3}
        )
        self.entry = SimpleNamespace(
            options={}, data={LIGHT_SLOT_KEYS[0]: self.light.entity_id, CONF_MEDIA_PLAYER: self.media.entity_id}
        )
        self.hass = SimpleNamespace(
            states={state.entity_id: state for state in (self.light, self.media)},
            services=SimpleNamespace(has_service=Mock(), async_call=AsyncMock()),
        )

    async def test_v3_bridge_receives_only_unchanged_runtime_envelope(self) -> None:
        self.hass.services.has_service.side_effect = lambda _domain, name: "orbit" not in name
        with patch.object(broker, "_bridge_action_name", side_effect=lambda _h, _e, action: action):
            await broker.async_sync_runtime_state(self.hass, self.entry, 9, 23)
        self.hass.services.async_call.assert_awaited_once()
        (_, service, data), _ = self.hass.services.async_call.await_args
        self.assertEqual(service, "passion_wave_receive_runtime_state")
        self.assertEqual((data["session"], data["sequence"]), (9, 23))
        payload = json.loads(data["payload"])
        self.assertEqual(payload["lights"][0], {"on": True, "brightness": 50})
        self.assertEqual(payload["volume"], 30)
        self.assertEqual(payload["title"], "Fixture")
        self.assertFalse(any(key.startswith("orbit") for key in payload))

    async def test_v4_gets_optional_generation_bound_targets(self) -> None:
        self.hass.services.has_service.return_value = True
        with patch.object(broker, "_bridge_action_name", side_effect=lambda _h, _e, action: action):
            await broker.async_sync_runtime_state(self.hass, self.entry, 9, 24)
        self.assertEqual(self.hass.services.async_call.await_count, 2)
        (_, service, data), _ = self.hass.services.async_call.await_args
        self.assertEqual(service, "passion_wave_receive_orbit_targets")
        self.assertEqual((data["session"], data["sequence"]), (9, 24))
        self.assertEqual(json.loads(data["payload"]), [True, [[1, 2000, 6500, 3000], *([[0, 0, 0, 0]] * 3)]])

    async def test_alarm_sound_is_an_announcement_and_zero_stays_silent(self) -> None:
        with patch.object(broker, "get_url", return_value="http://ha.local:8123"):
            await broker._async_execute_ha_action(
                self.hass, self.entry, {"kind": 18, "entity": "media_player.fixture", "value": 0}
            )
            self.hass.services.async_call.assert_not_awaited()
            await broker._async_execute_ha_action(
                self.hass, self.entry, {"kind": 18, "entity": "media_player.fixture", "value": 35}
            )
        self.hass.services.async_call.assert_awaited_once_with(
            "media_player",
            "play_media",
            {
                "entity_id": "media_player.fixture",
                "media_content_id": "http://ha.local:8123/passion_wave/alarm.wav",
                "media_content_type": "music",
                "announce": True,
                "extra": {"announce_volume": 35, "use_pre_announce": False},
            },
            blocking=False,
        )

    async def test_kelvin_writes_only_an_assigned_on_lamp_within_capability(self) -> None:
        await broker._async_execute_ha_action(
            self.hass, self.entry, {"kind": 17, "entity": self.light.entity_id, "value": 4100}
        )
        self.hass.services.async_call.assert_awaited_once_with(
            "light",
            "turn_on",
            {"entity_id": self.light.entity_id, "color_temp_kelvin": 4100},
            blocking=False,
        )
        for entity, value in ((self.light.entity_id, 1950), ("light.other", 3000)):
            with self.assertRaises(HomeAssistantError):
                await broker._async_execute_ha_action(
                    self.hass, self.entry, {"kind": 17, "entity": entity, "value": value}
                )
        self.hass.services.async_call.assert_awaited_once()
