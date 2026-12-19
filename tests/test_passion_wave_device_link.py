"""Every device of a PassionWave system links to the knob's web interface."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.passion_wave import device_link
from custom_components.passion_wave.const import (
    CONF_BRIDGE_REGISTRATION_ENTITY,
    CONF_S3_CONFIG_ENTRY_ID,
    DOMAIN,
)

ROOT = Path(__file__).resolve().parents[1]


class FakeDevices:
    def __init__(self, devices):
        self.devices = {device.id: device for device in devices}
        self.writes = []

    def async_get(self, device_id):
        return self.devices.get(device_id)

    def async_get_device_by_identifier(self, identifier, config_entry_id):
        return next(
            (
                device
                for device in self.devices.values()
                if identifier in device.identifiers
                and device.config_entry_id == config_entry_id
            ),
            None,
        )

    def async_update_device(self, device_id, configuration_url):
        self.writes.append((device_id, configuration_url))
        self.devices[device_id].configuration_url = configuration_url


def _device(device_id, config_entry_id, identifiers=frozenset(), url=None):
    return SimpleNamespace(
        id=device_id,
        config_entry_id=config_entry_id,
        identifiers=set(identifiers),
        configuration_url=url,
    )


@pytest.fixture
def system(monkeypatch):
    devices = FakeDevices(
        [
            _device("orbit", "pw", {(DOMAIN, "orbit-unique")}),
            _device("s3", "esphome-s3"),
            _device("bridge", "esphome-bridge"),
            _device("other", "esphome-other"),
        ]
    )
    entities = {"text.bridge_registration": SimpleNamespace(device_id="bridge")}
    config_entries = {
        "esphome-s3": SimpleNamespace(data={"host": "192.168.2.122"}),
    }
    hass = SimpleNamespace(
        config_entries=SimpleNamespace(async_get_entry=config_entries.get)
    )
    entry = SimpleNamespace(
        entry_id="pw",
        unique_id="orbit-unique",
        data={
            CONF_S3_CONFIG_ENTRY_ID: "esphome-s3",
            CONF_BRIDGE_REGISTRATION_ENTITY: "text.bridge_registration",
        },
        options={},
    )
    tracked = {}

    def track(_hass, device_ids, action):
        tracked["ids"] = list(device_ids)
        tracked["action"] = action
        return lambda: tracked.setdefault("unsubscribed", True)

    monkeypatch.setattr(device_link.dr, "async_get", lambda _hass: devices)
    monkeypatch.setattr(
        device_link.dr,
        "async_entries_for_config_entry",
        lambda registry, entry_id: [
            device
            for device in registry.devices.values()
            if device.config_entry_id == entry_id
        ],
    )
    monkeypatch.setattr(
        device_link.er,
        "async_get",
        lambda _hass: SimpleNamespace(async_get=entities.get),
    )
    monkeypatch.setattr(
        device_link, "async_track_device_registry_updated_event", track
    )
    return SimpleNamespace(
        hass=hass,
        entry=entry,
        devices=devices,
        tracked=tracked,
        config_entries=config_entries,
    )


@pytest.mark.parametrize(
    ("host", "url"),
    [
        ("192.168.2.122", "http://192.168.2.122/"),
        ("passionwave-rotaryknob-6ea024.local.", "http://passionwave-rotaryknob-6ea024.local/"),
        ("fd00::12", "http://[fd00::12]/"),
        ("[fd00::12]", "http://[fd00::12]/"),
        (None, None),
        ("", None),
        ("  ", None),
        ("evil/path", None),
        ("user@host", None),
    ],
)
def test_web_interface_url(host, url):
    assert device_link.web_interface_url(host) == url


def test_orbit_s3_and_bridge_get_the_knob_link(system):
    assert device_link.linked_device_ids(system.hass, system.entry) == [
        "orbit",
        "s3",
        "bridge",
    ]
    unsubscribe = device_link.async_track_links(system.hass, system.entry)

    for device_id in ("orbit", "s3", "bridge"):
        assert (
            system.devices.devices[device_id].configuration_url
            == "http://192.168.2.122/"
        )
    assert system.devices.devices["other"].configuration_url is None
    assert system.tracked["ids"] == ["orbit", "s3", "bridge"]
    unsubscribe()
    assert system.tracked["unsubscribed"]


def test_unchanged_link_is_not_rewritten(system):
    device_link.async_apply_links(system.hass, system.entry)
    writes = list(system.devices.writes)
    device_link.async_apply_links(system.hass, system.entry)
    assert system.devices.writes == writes


def test_link_survives_esphome_reconnect_with_a_new_address(system):
    device_link.async_track_links(system.hass, system.entry)
    # ESPHome reconnects after a DHCP change: it stores the new host and
    # writes configuration_url=None because the knob has no web_server.
    system.config_entries["esphome-s3"].data["host"] = "192.168.2.140"
    system.devices.devices["s3"].configuration_url = None
    system.tracked["action"](
        SimpleNamespace(
            data={
                "action": "update",
                "device_id": "s3",
                "changes": {"configuration_url": "http://192.168.2.122/"},
            }
        )
    )
    assert system.devices.devices["s3"].configuration_url == "http://192.168.2.140/"


def test_unrelated_device_updates_are_ignored(system):
    device_link.async_track_links(system.hass, system.entry)
    writes = list(system.devices.writes)
    system.tracked["action"](
        SimpleNamespace(
            data={"action": "update", "device_id": "s3", "changes": {"sw_version": "x"}}
        )
    )
    system.tracked["action"](SimpleNamespace(data={"action": "remove", "device_id": "s3"}))
    assert system.devices.writes == writes


def test_no_link_without_a_known_s3_host(system):
    system.config_entries["esphome-s3"].data.pop("host")
    assert device_link.async_apply_links(system.hass, system.entry) is None
    assert system.devices.writes == []


def test_setup_registers_and_releases_the_link_tracker():
    source = (ROOT / "custom_components/passion_wave/__init__.py").read_text()
    assert "entry.async_on_unload(device_link.async_track_links(hass, entry))" in source
