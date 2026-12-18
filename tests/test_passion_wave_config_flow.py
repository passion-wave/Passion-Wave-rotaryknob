"""Focused tests for the PassionWave customer target flow."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from custom_components.passion_wave import _apply_processor_titles
from custom_components.passion_wave.config_flow import (
    PassionWaveConfigFlow,
    _assignment_error,
    _abort_matching_discovery_flows,
    _connection_schema,
    _current_s3_light_defaults,
    _library_schema,
    _lights_schema,
)
from custom_components.passion_wave.const import (
    BRIDGE_PROJECT_NAME,
    BRIDGE_REGISTRATION_ORIGINAL_NAME,
    CONF_BRIDGE_REGISTRATION_ENTITY,
    CONF_LIGHT_SLOT_1,
    CONF_LIGHT_SLOT_2,
    CONF_LIGHT_SLOT_3,
    CONF_LIGHT_SLOT_4,
    CONF_MA_CONFIG_ENTRY_ID,
    CONF_MEDIA_PLAYER,
    CONF_ONBOARDING_PAIR,
    CONF_PRODUCT_NAME,
    CONF_S3_CONFIG_ENTRY_ID,
    LIGHT_ENTITY_ORIGINAL_NAMES,
    MEDIA_ALLOW_ALL_EXCEPT,
    MEDIA_ALLOW_SELECTED,
    MEDIA_ENTITY_ORIGINAL_NAME,
    S3_PROJECT_NAME,
)
from custom_components.passion_wave.entity import target_options
from custom_components.passion_wave.pairing import (
    DiscoveredEndpoint,
    async_suppress_pending_esphome_discovery,
    discovered_rotaryknobs,
)


class FakeStates:
    """Small state-machine subset used by schema builders."""

    def __init__(self, states):
        self._states = states

    def get(self, entity_id):
        return self._states.get(entity_id)


class FakeConfigEntries:
    """Small config-entry manager subset used by schema builders."""

    def __init__(self, entries):
        self._entries = entries
        self.updated = []

    def async_entries(self, domain):
        return [entry for entry in self._entries if entry.domain == domain]

    def async_get_entry(self, entry_id):
        return next(
            (entry for entry in self._entries if entry.entry_id == entry_id),
            None,
        )

    def async_update_entry(self, entry, **changes):
        self.updated.append((entry.entry_id, changes))
        for key, value in changes.items():
            setattr(entry, key, value)


class FakeFlowManager:
    """Config-flow subset that exposes a delayed ESPHome race."""

    def __init__(self, mac_address):
        self._mac_address = mac_address
        self._polls = 0
        self.aborted = []

    def async_progress_by_handler(self, handler, *, include_uninitialized):
        assert handler == "esphome"
        assert include_uninitialized is True
        self._polls += 1
        if self._polls < 3 or self.aborted:
            return []
        return [
            {
                "flow_id": "delayed-esphome-flow",
                "context": {"unique_id": self._mac_address},
            }
        ]

    def async_abort(self, flow_id):
        self.aborted.append(flow_id)


def _entity(
    entity_id,
    *,
    platform,
    original_name=None,
    config_entry_id=None,
    disabled_by=None,
    unique_id=None,
):
    return SimpleNamespace(
        entity_id=entity_id,
        domain=entity_id.split(".", 1)[0],
        platform=platform,
        original_name=original_name,
        config_entry_id=config_entry_id,
        disabled_by=disabled_by,
        name=None,
        unique_id=unique_id,
    )


def _state(value, friendly_name=None):
    return SimpleNamespace(
        state=value,
        attributes=({"friendly_name": friendly_name} if friendly_name else {}),
    )


def test_library_form_requires_individual_approvals():
    uri = "library://playlist/7"
    schema = _library_schema(
        {"playlist": [{"uri": uri, "name": "Test playlist"}]},
        {"visible_playlists": ["__all__", uri], "radio_approval_mode": MEDIA_ALLOW_ALL_EXCEPT},
    )

    defaults = schema({})
    assert defaults["playlist_approval_mode"] == MEDIA_ALLOW_SELECTED
    assert defaults["radio_approval_mode"] == MEDIA_ALLOW_ALL_EXCEPT
    assert defaults["visible_playlists"] == [uri]
    assert defaults["excluded_playlists"] == []
    playlist_selector = next(value for key, value in schema.schema.items()
                             if key.schema == "visible_playlists")
    assert playlist_selector.config["options"] == [{"value": uri, "label": "Test playlist"}]


def test_bridge_discovery_stays_hidden_behind_passion_wave():
    """The Bridge matcher suppresses ESPHome without a second customer tile."""
    flow = PassionWaveConfigFlow()
    flow.hass = SimpleNamespace()
    discovery_info = SimpleNamespace(
        properties={
            "mac": "44:1d:64:91:8d:3c",
            "project_name": BRIDGE_PROJECT_NAME,
            "pw_pair": "a" * 64,
            "pw_name": "Test",
        },
        hostname="passionwave-knob-bridge-918d3c.local.",
        port=6053,
    )

    with patch(
        "custom_components.passion_wave.config_flow.schedule_esphome_discovery_suppression"
    ) as suppress:
        result = asyncio.run(flow.async_step_zeroconf(discovery_info))

    assert result["type"] == "abort"
    assert result["reason"] == "bridge_transport"
    suppress.assert_called_once_with(flow.hass, "44:1d:64:91:8d:3c")


def test_delayed_esphome_discovery_is_suppressed():
    """A native ESPHome tile appearing after PassionWave is still removed."""
    mac_address = "44:1d:64:91:8d:3c"
    flow_manager = FakeFlowManager(mac_address)
    hass = SimpleNamespace(
        config_entries=SimpleNamespace(flow=flow_manager),
    )

    with (
        patch(
            "custom_components.passion_wave.pairing.asyncio.sleep",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.passion_wave.pairing.existing_esphome_entry",
            side_effect=[None, None, None, object()],
        ),
    ):
        asyncio.run(async_suppress_pending_esphome_discovery(hass, mac_address))

    assert flow_manager.aborted == ["delayed-esphome-flow"]


def test_manual_onboarding_aborts_only_matching_discovery_flow():
    """A matching Zeroconf dialog must not block an explicit user flow."""
    progress = [
        {
            "flow_id": "manual-flow",
            "context": {
                "source": "user",
                "unique_id": "rotaryknob_20:6e:f1:a1:42:a4",
            },
        },
        {
            "flow_id": "marco-discovery",
            "context": {
                "source": "zeroconf",
                "unique_id": "rotaryknob_20:6e:f1:a1:42:a4",
            },
        },
        {
            "flow_id": "timo-discovery",
            "context": {
                "source": "zeroconf",
                "unique_id": "rotaryknob_20:6e:f1:a1:3c:8c",
            },
        },
    ]
    manager = SimpleNamespace(
        async_progress_by_handler=lambda handler, include_uninitialized: progress,
        async_abort=lambda flow_id: aborted.append(flow_id),
    )
    aborted = []
    hass = SimpleNamespace(config_entries=SimpleNamespace(flow=manager))

    _abort_matching_discovery_flows(
        hass,
        "manual-flow",
        "rotaryknob_20:6e:f1:a1:42:a4",
    )

    assert aborted == ["marco-discovery"]


def test_connection_schema_exposes_all_customer_assignments():
    """Display, Bridge and Music Assistant choices remain visible."""
    entities = {
        "text.media": _entity(
            "text.media",
            platform="esphome",
            original_name=MEDIA_ENTITY_ORIGINAL_NAME.replace(
                "Rotaryknob", "RotaryKnob"
            ),
            config_entry_id="s3-entry",
        ),
        "text.registration": _entity(
            "text.registration",
            platform="esphome",
            original_name=BRIDGE_REGISTRATION_ORIGINAL_NAME,
            config_entry_id="bridge-entry",
        ),
        "media_player.living_room": _entity(
            "media_player.living_room",
            platform="music_assistant",
            config_entry_id="ma-entry",
        ),
    }
    registry = SimpleNamespace(entities=entities)
    hass = SimpleNamespace(
        states=FakeStates(
            {
                "text.registration": _state("", "RotaryKnob Bridge registration"),
                "media_player.living_room": _state("idle", "Living room"),
            }
        ),
        config_entries=FakeConfigEntries(
            [
                SimpleNamespace(
                    entry_id="s3-entry",
                    domain="esphome",
                    title="PassionWave RotaryKnob",
                    unique_id="20:6e:f1:a1:3c:8c",
                    data={"host": "timo-display.local"},
                ),
                SimpleNamespace(
                    entry_id="ma-entry",
                    domain="music_assistant",
                    title="Music Assistant",
                    unique_id="ma-entry",
                    data={},
                ),
            ]
        ),
    )

    with patch(
        "custom_components.passion_wave.config_flow.er.async_get",
        return_value=registry,
    ):
        result = _connection_schema(hass)(
            {
                CONF_S3_CONFIG_ENTRY_ID: "s3-entry",
                CONF_BRIDGE_REGISTRATION_ENTITY: "text.registration",
                CONF_MA_CONFIG_ENTRY_ID: "ma-entry",
                CONF_MEDIA_PLAYER: "media_player.living_room",
            }
        )

    assert result[CONF_S3_CONFIG_ENTRY_ID] == "s3-entry"
    assert result[CONF_BRIDGE_REGISTRATION_ENTITY] == "text.registration"
    assert result[CONF_MA_CONFIG_ENTRY_ID] == "ma-entry"
    assert result[CONF_MEDIA_PLAYER] == "media_player.living_room"


def _media_player_choices(schema):
    for marker, field in schema.schema.items():
        if str(marker) == CONF_MEDIA_PLAYER:
            return {
                option["value"]: option["label"]
                for option in field.config["options"]
            }
    raise AssertionError("media player field missing")


def test_connection_schema_offers_only_reachable_music_assistant_players():
    """A stale Music Assistant player (old AirPlay speaker) is not offered."""
    entities = {
        "media_player.roam_2": _entity(
            "media_player.roam_2", platform="music_assistant", config_entry_id="ma-entry"
        ),
        "media_player.sonos_roam_airplay": _entity(
            "media_player.sonos_roam_airplay",
            platform="music_assistant",
            config_entry_id="ma-entry",
        ),
    }
    registry = SimpleNamespace(entities=entities)
    hass = SimpleNamespace(
        states=FakeStates(
            {
                "media_player.roam_2": _state("idle", "Roam 2"),
                "media_player.sonos_roam_airplay": _state("unavailable", "Sonos Roam"),
            }
        ),
        config_entries=FakeConfigEntries(
            [
                SimpleNamespace(
                    entry_id="ma-entry",
                    domain="music_assistant",
                    title="Music Assistant",
                    unique_id="ma-entry",
                    data={},
                ),
            ]
        ),
    )

    with patch(
        "custom_components.passion_wave.config_flow.er.async_get",
        return_value=registry,
    ):
        fresh = _media_player_choices(
            _connection_schema(hass, allow_processor_selection=False)
        )
        configured = _media_player_choices(
            _connection_schema(
                hass,
                {CONF_MEDIA_PLAYER: "media_player.sonos_roam_airplay"},
                allow_processor_selection=False,
            )
        )

    assert fresh == {"media_player.roam_2": "Roam 2"}
    assert configured["media_player.roam_2"] == "Roam 2"
    assert "nicht erreichbar" in configured["media_player.sonos_roam_airplay"]


def test_connection_schema_hides_processors_owned_by_another_product():
    """An assigned Marco processor cannot be selected while creating Timo."""
    entities = {
        "text.timo_media": _entity(
            "text.timo_media",
            platform="esphome",
            original_name=MEDIA_ENTITY_ORIGINAL_NAME,
            config_entry_id="s3-timo",
        ),
        "text.marco_media": _entity(
            "text.marco_media",
            platform="esphome",
            original_name=MEDIA_ENTITY_ORIGINAL_NAME,
            config_entry_id="s3-marco",
        ),
        "text.timo_registration": _entity(
            "text.timo_registration",
            platform="esphome",
            original_name=BRIDGE_REGISTRATION_ORIGINAL_NAME,
            config_entry_id="bridge-timo",
            unique_id="44:1d:64:91:8d:3c-registration",
        ),
        "text.marco_registration": _entity(
            "text.marco_registration",
            platform="esphome",
            original_name=BRIDGE_REGISTRATION_ORIGINAL_NAME,
            config_entry_id="bridge-marco",
            unique_id="44:1d:64:91:86:b4-registration",
        ),
    }
    entries = [
        SimpleNamespace(
            entry_id="s3-timo", domain="esphome", title="Timo", unique_id="a13c8c",
            data={"host": "timo-display.local"}, options={},
        ),
        SimpleNamespace(
            entry_id="s3-marco", domain="esphome", title="Marco", unique_id="a142a4",
            data={"host": "marco-display.local"}, options={},
        ),
        SimpleNamespace(
            entry_id="bridge-timo", domain="esphome", title="Timo Bridge",
            unique_id="918d3c", data={"host": "timo-bridge.local"}, options={},
        ),
        SimpleNamespace(
            entry_id="bridge-marco", domain="esphome", title="Marco Bridge",
            unique_id="9186b4", data={"host": "marco-bridge.local"}, options={},
        ),
        SimpleNamespace(
            entry_id="pw-marco", domain="passion_wave", title="Marco",
            unique_id="rotaryknob_a142a4",
            data={
                CONF_S3_CONFIG_ENTRY_ID: "s3-marco",
                CONF_BRIDGE_REGISTRATION_ENTITY: "text.marco_registration",
            },
            options={},
        ),
    ]
    hass = SimpleNamespace(
        states=FakeStates(
            {
                "text.timo_registration": _state(""),
                "text.marco_registration": _state("pw-marco"),
            }
        ),
        config_entries=FakeConfigEntries(entries),
    )

    with patch(
        "custom_components.passion_wave.config_flow.er.async_get",
        return_value=SimpleNamespace(entities=entities),
    ):
        schema = _connection_schema(hass)

    option_sets = {
        marker.schema: field.config["options"]
        for marker, field in schema.schema.items()
        if "options" in field.config
    }
    assert [item["value"] for item in option_sets[CONF_S3_CONFIG_ENTRY_ID]] == [
        "s3-timo"
    ]
    assert [
        item["value"]
        for item in option_sets[CONF_BRIDGE_REGISTRATION_ENTITY]
    ] == ["text.timo_registration"]
    assert "DISPLAY / S3 — Timo — ID A13C8C — timo-display.local" in {
        item["label"] for item in option_sets[CONF_S3_CONFIG_ENTRY_ID]
    }
    assert any(
        item["label"].startswith("BRIDGE / ESP32 —")
        and item["label"].endswith("timo-bridge.local")
        for item in option_sets[CONF_BRIDGE_REGISTRATION_ENTITY]
    )


def test_owned_bridge_is_rejected_and_current_options_owner_is_allowed():
    """The config flow cannot overwrite Marco, while Marco may keep its Bridge."""
    marco = SimpleNamespace(
        entry_id="pw-marco",
        domain="passion_wave",
        title="Marco",
        data={CONF_BRIDGE_REGISTRATION_ENTITY: "text.marco_registration"},
        options={},
    )
    hass = SimpleNamespace(
        states=FakeStates({"text.marco_registration": _state("pw-marco")}),
        config_entries=FakeConfigEntries([marco]),
    )
    selection = {
        CONF_S3_CONFIG_ENTRY_ID: "s3-timo",
        CONF_BRIDGE_REGISTRATION_ENTITY: "text.marco_registration",
    }

    assert _assignment_error(hass, selection, owner_entry_id=None) == (
        "bridge_already_owned"
    )
    assert _assignment_error(hass, selection, owner_entry_id="pw-marco") is None


def test_connection_requires_final_processor_confirmation():
    """No new entry proceeds to mutable setup before identities are confirmed."""
    registration = _entity(
        "text.timo_registration",
        platform="esphome",
        original_name=BRIDGE_REGISTRATION_ORIGINAL_NAME,
        config_entry_id="bridge-timo",
        unique_id="918d3c-registration",
    )
    registry = SimpleNamespace(
        entities={
            registration.entity_id: registration,
            "text.timo_media": _entity(
                "text.timo_media",
                platform="esphome",
                original_name=MEDIA_ENTITY_ORIGINAL_NAME,
                config_entry_id="s3-timo",
            ),
        },
        async_get=lambda entity_id: (
            registration if entity_id == registration.entity_id else None
        ),
    )
    entries = [
        SimpleNamespace(
            entry_id="s3-timo", domain="esphome", title="Timo Display",
            unique_id="a13c8c", data={"host": "timo-display.local"}, options={},
        ),
        SimpleNamespace(
            entry_id="bridge-timo", domain="esphome", title="Timo Bridge",
            unique_id="918d3c", data={"host": "timo-bridge.local"}, options={},
        ),
    ]
    hass = SimpleNamespace(
        states=FakeStates({registration.entity_id: _state("", "Timo Bridge")}),
        config_entries=FakeConfigEntries(entries),
    )
    flow = PassionWaveConfigFlow()
    flow.hass = hass
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = lambda: None
    flow._processor_data = {
        CONF_PRODUCT_NAME: "Wohnzimmer",
        CONF_ONBOARDING_PAIR: "a" * 64,
        CONF_S3_CONFIG_ENTRY_ID: "s3-timo",
        CONF_BRIDGE_REGISTRATION_ENTITY: registration.entity_id,
    }
    user_input = {
        CONF_MA_CONFIG_ENTRY_ID: "ma-entry",
        CONF_MEDIA_PLAYER: "media_player.move_2",
    }

    with (
        patch(
            "custom_components.passion_wave.config_flow.er.async_get",
            return_value=registry,
        ),
        patch(
            "custom_components.passion_wave.config_flow._s3_config_entry_is_valid",
            return_value=True,
        ),
        patch(
            "custom_components.passion_wave.config_flow.s3_product_unique_id",
            return_value="rotaryknob_a13c8c",
        ),
        patch(
            "custom_components.passion_wave.config_flow._abort_matching_discovery_flows"
        ),
    ):
        result = asyncio.run(flow.async_step_connection(user_input))

    assert result["type"] == "form"
    assert result["step_id"] == "confirm"
    assert result["description_placeholders"]["display"].startswith(
        "Wohnzimmer_rotaryknob_Display ← DISPLAY / S3"
    )
    assert result["description_placeholders"]["bridge"].startswith(
        "Wohnzimmer_rotaryknob_Bridge ← BRIDGE / ESP32"
    )
    assert flow._pending_data[CONF_BRIDGE_REGISTRATION_ENTITY] == (
        "text.timo_registration"
    )


def test_one_product_name_labels_both_esphome_processors():
    """The chosen customer name becomes two role-specific HA entry titles."""
    s3 = SimpleNamespace(
        entry_id="s3-timo", domain="esphome", title="PassionWave RotaryKnob"
    )
    bridge = SimpleNamespace(
        entry_id="bridge-timo",
        domain="esphome",
        title="PassionWave RotaryKnob Bridge",
    )
    manager = FakeConfigEntries([s3, bridge])
    registration = _entity(
        "text.timo_registration",
        platform="esphome",
        original_name=BRIDGE_REGISTRATION_ORIGINAL_NAME,
        config_entry_id="bridge-timo",
    )
    registry = SimpleNamespace(
        async_get=lambda entity_id: (
            registration if entity_id == registration.entity_id else None
        )
    )
    hass = SimpleNamespace(config_entries=manager)
    entry = SimpleNamespace(
        entry_id="pw-timo",
        title="PassionWave RotaryKnob",
        data={
            CONF_PRODUCT_NAME: "Wohnzimmer",
            CONF_S3_CONFIG_ENTRY_ID: "s3-timo",
            CONF_BRIDGE_REGISTRATION_ENTITY: registration.entity_id,
        },
        options={},
    )

    with patch(
        "custom_components.passion_wave.er.async_get", return_value=registry
    ):
        _apply_processor_titles(hass, entry)

    assert s3.title == "Wohnzimmer_rotaryknob_Display"
    assert bridge.title == "Wohnzimmer_rotaryknob_Bridge"
    assert entry.title == "Wohnzimmer_rotaryknob"
    assert manager.updated == [
        ("s3-timo", {"title": "Wohnzimmer_rotaryknob_Display"}),
        ("bridge-timo", {"title": "Wohnzimmer_rotaryknob_Bridge"}),
        ("pw-timo", {"title": "Wohnzimmer_rotaryknob"}),
    ]


def test_connection_form_routes_submit_to_connection_step():
    """Submitting assignments must not restart the user/pairing step."""
    registry = SimpleNamespace(entities={})
    hass = SimpleNamespace(
        states=FakeStates({}),
        config_entries=FakeConfigEntries([]),
    )
    flow = PassionWaveConfigFlow()
    flow.hass = hass
    flow._processor_data = {CONF_PRODUCT_NAME: "Test", CONF_ONBOARDING_PAIR: "a" * 64}

    with patch(
        "custom_components.passion_wave.config_flow.er.async_get",
        return_value=registry,
    ):
        result = asyncio.run(flow.async_step_connection())

    assert result["step_id"] == "connection"
    assert set(map(str, result["data_schema"].schema)) == {
        CONF_MA_CONFIG_ENTRY_ID,
        CONF_MEDIA_PLAYER,
    }


def _flashed_endpoint(role, mac_suffix, pair_hash, product_name="Test"):
    return DiscoveredEndpoint(
        host=f"device-{mac_suffix}.local",
        port=6053,
        project_name=role,
        friendly_name=product_name,
        mac_address=f"00:00:00:00:00:{mac_suffix}",
        pair_hash=pair_hash,
        product_name=product_name,
    )


def test_pair_hash_never_links_foreign_or_duplicate_processors():
    """Names alone are insufficient, and ambiguous hashes never reach provisioning."""
    display = _flashed_endpoint(S3_PROJECT_NAME, "01", "a" * 64)
    bridge = _flashed_endpoint(BRIDGE_PROJECT_NAME, "02", "a" * 64)
    foreign = _flashed_endpoint(BRIDGE_PROJECT_NAME, "03", "b" * 64)
    duplicate = _flashed_endpoint(BRIDGE_PROJECT_NAME, "04", "a" * 64)
    assert not discovered_rotaryknobs([display, foreign])
    assert not discovered_rotaryknobs([display, bridge, foreign, duplicate])
    assert list(discovered_rotaryknobs([display, bridge, foreign])) == [display.pair_hash]


def test_setup_shows_one_choice_per_complete_rotaryknob():
    display = _flashed_endpoint(S3_PROJECT_NAME, "01", "a" * 64)
    bridge = _flashed_endpoint(BRIDGE_PROJECT_NAME, "02", "a" * 64)
    foreign = _flashed_endpoint(BRIDGE_PROJECT_NAME, "03", "b" * 64)
    flow = PassionWaveConfigFlow()
    flow.hass = SimpleNamespace()
    with (
        patch(
            "custom_components.passion_wave.config_flow.async_discover_endpoints",
            new=AsyncMock(return_value=[display, bridge, foreign]),
        ),
        patch("custom_components.passion_wave.config_flow.schedule_esphome_discovery_suppression"),
        patch.object(flow, "_pair_already_owned", return_value=False),
    ):
        result = asyncio.run(flow.async_step_pair())
    schema = result["data_schema"].schema
    assert list(map(str, schema)) == [CONF_ONBOARDING_PAIR]
    choice = next(iter(schema.values()))
    assert choice.config["options"] == [{"value": "a" * 64, "label": "Test · AAAAAAAA"}]


def test_pairing_with_missing_bridge_does_not_provision_a_foreign_one():
    display = _flashed_endpoint(S3_PROJECT_NAME, "01", "a" * 64)
    foreign = _flashed_endpoint(BRIDGE_PROJECT_NAME, "03", "b" * 64)
    flow = PassionWaveConfigFlow()
    flow.hass = SimpleNamespace()
    with (
        patch(
            "custom_components.passion_wave.config_flow.async_discover_endpoints",
            new=AsyncMock(return_value=[display, foreign]),
        ),
        patch("custom_components.passion_wave.config_flow.schedule_esphome_discovery_suppression"),
        patch("custom_components.passion_wave.config_flow.async_secure_pair_endpoint") as provision,
    ):
        result = asyncio.run(flow.async_step_pair({CONF_ONBOARDING_PAIR: display.pair_hash}))
    assert result["errors"] == {"base": "endpoint_unavailable"}
    assert result["data_schema"].schema == {}
    provision.assert_not_called()


def test_pairing_waits_for_selected_devices_when_another_knob_is_connected():
    """Existing ESPHome entities cannot trigger the new knob's connection form."""
    s3 = SimpleNamespace(domain="esphome", entry_id="s3-new")
    bridge = SimpleNamespace(domain="esphome", entry_id="bridge-new")
    old_registration = _entity(
        "text.old_bridge_registration",
        platform="esphome",
        original_name=BRIDGE_REGISTRATION_ORIGINAL_NAME,
        config_entry_id="bridge-old",
    )
    entities = {old_registration.entity_id: old_registration}
    pending = iter(
        (
            _entity(
                "text.new_s3_media",
                platform="esphome",
                original_name=MEDIA_ENTITY_ORIGINAL_NAME,
                config_entry_id=s3.entry_id,
            ),
            _entity(
                "text.new_bridge_registration",
                platform="esphome",
                original_name=BRIDGE_REGISTRATION_ORIGINAL_NAME,
                config_entry_id=bridge.entry_id,
            ),
        )
    )

    async def register_next_entity(_delay):
        entity = next(pending)
        entities[entity.entity_id] = entity

    flow = PassionWaveConfigFlow()
    flow.hass = SimpleNamespace(config_entries=FakeConfigEntries([s3, bridge]))
    s3_endpoint = _flashed_endpoint(S3_PROJECT_NAME, "01", "a" * 64)
    bridge_endpoint = _flashed_endpoint(BRIDGE_PROJECT_NAME, "02", "a" * 64)

    with (
        patch(
            "custom_components.passion_wave.config_flow.er.async_get",
            return_value=SimpleNamespace(entities=entities),
        ),
        patch(
            "custom_components.passion_wave.config_flow.async_discover_endpoints",
            new=AsyncMock(return_value=[s3_endpoint, bridge_endpoint]),
        ),
        patch("custom_components.passion_wave.config_flow.schedule_esphome_discovery_suppression"),
        patch.object(flow, "_pair_already_owned", return_value=False),
        patch.object(flow, "async_set_unique_id", new=AsyncMock()),
        patch.object(flow, "_abort_if_unique_id_configured"),
        patch(
            "custom_components.passion_wave.config_flow.async_secure_pair_endpoint",
            new=AsyncMock(side_effect=[s3, bridge]),
        ) as pair,
        patch(
            "custom_components.passion_wave.config_flow.asyncio.sleep",
            side_effect=register_next_entity,
        ) as sleep,
        patch.object(
            flow, "async_step_connection", return_value={"step_id": "connection"}
        ),
    ):
        result = asyncio.run(
            flow.async_step_pair(
                {CONF_ONBOARDING_PAIR: s3_endpoint.pair_hash}
            )
        )

    assert result["step_id"] == "connection"
    assert [call.args for call in pair.await_args_list] == [
        (flow.hass, s3_endpoint, S3_PROJECT_NAME),
        (flow.hass, bridge_endpoint, BRIDGE_PROJECT_NAME),
    ]
    assert sleep.await_count == 2
    assert flow._processor_data == {
        CONF_PRODUCT_NAME: "Test",
        CONF_ONBOARDING_PAIR: s3_endpoint.pair_hash,
        CONF_S3_CONFIG_ENTRY_ID: "s3-new",
        CONF_BRIDGE_REGISTRATION_ENTITY: "text.new_bridge_registration",
    }


def test_light_schema_supports_order_and_empty_positions():
    """Four ordered positions accept real lights and omitted empty slots."""
    light = _entity("light.vitrine", platform="hue")
    registry = SimpleNamespace(entities={light.entity_id: light})
    hass = SimpleNamespace(
        states=FakeStates({light.entity_id: _state("off", "Vitrine")})
    )

    with patch(
        "custom_components.passion_wave.config_flow.er.async_get",
        return_value=registry,
    ):
        schema = _lights_schema(hass)
        result = schema({CONF_LIGHT_SLOT_1: "light.vitrine"})

    assert result[CONF_LIGHT_SLOT_1] == "light.vitrine"
    assert result[CONF_LIGHT_SLOT_2] == ""
    assert result[CONF_LIGHT_SLOT_3] == ""
    assert result[CONF_LIGHT_SLOT_4] == ""
    assert list(map(str, schema.schema)) == [
        CONF_LIGHT_SLOT_1, CONF_LIGHT_SLOT_2, CONF_LIGHT_SLOT_3, CONF_LIGHT_SLOT_4
    ]
    assert schema({}) == dict.fromkeys(schema({CONF_LIGHT_SLOT_1: ""}), "")


def test_existing_s3_light_targets_become_onboarding_defaults():
    """A retired blueprint's existing target values are adopted."""
    entities = {}
    states = {}
    for index, original_name in enumerate(LIGHT_ENTITY_ORIGINAL_NAMES, start=1):
        entity_id = f"text.light_slot_{index}"
        entities[entity_id] = _entity(
            entity_id,
            platform="esphome",
            original_name=original_name.replace("Rotaryknob", "RotaryKnob"),
            config_entry_id="s3-entry",
        )
        states[entity_id] = _state(f"light.customer_{index}")
    registry = SimpleNamespace(entities=entities)
    hass = SimpleNamespace(states=FakeStates(states))

    with patch(
        "custom_components.passion_wave.config_flow.er.async_get",
        return_value=registry,
    ):
        defaults = _current_s3_light_defaults(hass, "s3-entry")

    assert defaults == {
        CONF_LIGHT_SLOT_1: "light.customer_1",
        CONF_LIGHT_SLOT_2: "light.customer_2",
        CONF_LIGHT_SLOT_3: "light.customer_3",
        CONF_LIGHT_SLOT_4: "light.customer_4",
    }


def test_device_select_options_disambiguate_duplicate_friendly_names():
    """Device-page selects stay understandable without losing stable IDs."""
    first = _entity("light.first", platform="hue")
    second = _entity("light.second", platform="matter")
    registry = SimpleNamespace(
        entities={first.entity_id: first, second.entity_id: second}
    )
    hass = SimpleNamespace(
        config=SimpleNamespace(language="de"),
        states=FakeStates(
            {
                first.entity_id: _state("off", "Leselicht"),
                second.entity_id: _state("on", "Leselicht"),
            }
        ),
    )

    with patch(
        "custom_components.passion_wave.entity.er.async_get",
        return_value=registry,
    ):
        options = target_options(hass, domain="light", include_unassigned=True)

    assert options["Nicht belegt"] == ""
    assert options["Leselicht · light.first"] == "light.first"
    assert options["Leselicht · light.second"] == "light.second"


def test_reinstalled_knob_is_paired_again_into_its_existing_entry():
    """A website reinstall (new setup identity) keeps the existing entry."""
    old_hash, new_hash = "a" * 64, "b" * 64
    existing = SimpleNamespace(
        entry_id="pw-entry",
        title="Büro",
        data={
            CONF_ONBOARDING_PAIR: old_hash,
            CONF_S3_CONFIG_ENTRY_ID: "s3-entry",
            CONF_BRIDGE_REGISTRATION_ENTITY: "text.old_registration",
            CONF_MEDIA_PLAYER: "media_player.roam_2",
        },
        options={},
    )
    aborted = []
    flow = PassionWaveConfigFlow()
    flow.context = {}
    flow.hass = SimpleNamespace(
        config_entries=SimpleNamespace(
            async_entry_for_domain_unique_id=lambda domain, unique_id: existing,
            flow=SimpleNamespace(
                async_progress_by_handler=lambda handler: [],
                async_abort=aborted.append,
            ),
        )
    )

    async def set_unique_id(unique_id, **kwargs):
        flow.context["unique_id"] = unique_id

    flow.async_set_unique_id = set_unique_id
    discovery_info = SimpleNamespace(
        properties={
            "mac": "44:bd:8d:6e:a0:24",
            "project_name": S3_PROJECT_NAME,
            "pw_pair": new_hash,
            "pw_name": "Büro",
        },
        hostname="passionwave-rotaryknob-6ea024.local.",
        port=6053,
    )
    with patch(
        "custom_components.passion_wave.config_flow.schedule_esphome_discovery_suppression"
    ):
        form = asyncio.run(flow.async_step_zeroconf(discovery_info))
    assert form["type"] == "form"
    assert form["step_id"] == "repair"

    pair = SimpleNamespace(
        display=SimpleNamespace(pair_hash=new_hash), bridge=SimpleNamespace()
    )
    registration = SimpleNamespace(
        entity_id="text.new_registration", unique_id="bridge-unique"
    )
    updated = {}

    def update_reload_and_abort(entry, *, reason, **changes):
        updated.update(changes)
        return {"type": "abort", "reason": reason}

    flow.async_update_reload_and_abort = update_reload_and_abort
    flow._bridge_registration = lambda bridge_entry_id: registration
    with (
        patch(
            "custom_components.passion_wave.config_flow.async_discover_endpoints",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "custom_components.passion_wave.config_flow.discovered_rotaryknobs",
            return_value={new_hash: pair},
        ),
        patch(
            "custom_components.passion_wave.config_flow.async_secure_pair_endpoint",
            new=AsyncMock(
                side_effect=[
                    SimpleNamespace(entry_id="s3-entry"),
                    SimpleNamespace(entry_id="bridge-entry"),
                ]
            ),
        ),
        patch(
            "custom_components.passion_wave.config_flow._s3_config_entry_is_valid",
            return_value=True,
        ),
    ):
        result = asyncio.run(flow.async_step_repair({}))

    assert result == {"type": "abort", "reason": "repair_successful"}
    assert updated["data"][CONF_ONBOARDING_PAIR] == new_hash
    assert updated["data"][CONF_BRIDGE_REGISTRATION_ENTITY] == "text.new_registration"
    assert updated["data"][CONF_MEDIA_PLAYER] == "media_player.roam_2"
    assert "options" not in updated


def _existing_buero(pair_hash):
    return SimpleNamespace(
        entry_id="pw-entry",
        title="Büro",
        data={CONF_ONBOARDING_PAIR: pair_hash, CONF_S3_CONFIG_ENTRY_ID: "s3-entry"},
        options={},
    )


def _zeroconf_flow(existing, progress=()):
    aborted = []
    flow = PassionWaveConfigFlow()
    flow.context = {}
    flow.hass = SimpleNamespace(
        config_entries=SimpleNamespace(
            async_entry_for_domain_unique_id=lambda domain, unique_id: existing,
            flow=SimpleNamespace(
                async_progress_by_handler=lambda handler: list(progress),
                async_abort=aborted.append,
            ),
        )
    )

    async def set_unique_id(unique_id, **kwargs):
        flow.context["unique_id"] = unique_id

    flow.async_set_unique_id = set_unique_id
    return flow, aborted


def _discovery(pair_hash):
    return SimpleNamespace(
        properties={
            "mac": "44:bd:8d:6e:a0:24",
            "project_name": S3_PROJECT_NAME,
            "pw_pair": pair_hash,
            "pw_name": "Büro",
        },
        hostname="passionwave-rotaryknob-6ea024.local.",
        port=6053,
    )


def test_factory_reset_knob_with_the_same_identity_is_paired_again():
    """PW-HA-011: a reset keeps the setup identity but erases the key."""
    same_hash = "a" * 64
    flow, _ = _zeroconf_flow(_existing_buero(same_hash))
    with (
        patch(
            "custom_components.passion_wave.config_flow.schedule_esphome_discovery_suppression"
        ),
        patch(
            "custom_components.passion_wave.config_flow.async_accepts_zero_key",
            new=AsyncMock(return_value=True),
        ),
    ):
        form = asyncio.run(flow.async_step_zeroconf(_discovery(same_hash)))
    assert form["type"] == "form"
    assert form["step_id"] == "repair"


def test_paired_knob_with_the_same_identity_stays_configured():
    """A normal rediscovery (key still installed) must not offer a re-pair."""
    same_hash = "a" * 64
    flow, _ = _zeroconf_flow(_existing_buero(same_hash))

    def configured():
        raise RuntimeError("already_configured")

    flow._abort_if_unique_id_configured = configured
    with (
        patch(
            "custom_components.passion_wave.config_flow.schedule_esphome_discovery_suppression"
        ),
        patch(
            "custom_components.passion_wave.config_flow.async_accepts_zero_key",
            new=AsyncMock(return_value=False),
        ),
    ):
        try:
            asyncio.run(flow.async_step_zeroconf(_discovery(same_hash)))
        except RuntimeError as err:
            assert str(err) == "already_configured"
        else:
            raise AssertionError("expected already_configured")


def test_re_pair_closes_esphome_key_requests_of_both_processors():
    """PW-HA-011: ESPHome's reauth forms ask for a key the owner never had."""
    from custom_components.passion_wave.config_flow import _abort_esphome_reauth

    progress = [
        {"flow_id": "f1", "context": {"source": "reauth", "entry_id": "s3-entry"}},
        {"flow_id": "f2", "context": {"source": "reauth", "entry_id": "bridge-entry"}},
        {"flow_id": "f3", "context": {"source": "reauth", "entry_id": "other-knob"}},
        {"flow_id": "f4", "context": {"source": "zeroconf", "entry_id": "s3-entry"}},
    ]
    flow, aborted = _zeroconf_flow(None, progress)
    _abort_esphome_reauth(flow.hass, {"s3-entry", "bridge-entry"})
    assert aborted == ["f1", "f2"]
