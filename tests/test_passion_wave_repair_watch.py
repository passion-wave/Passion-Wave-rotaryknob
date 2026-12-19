"""PW-HA-012/013: rejected keys open one re-pair, without a restart."""

from types import SimpleNamespace

from custom_components.passion_wave import repair_watch
from custom_components.passion_wave.const import (
    CONF_BRIDGE_REGISTRATION_ENTITY,
    CONF_S3_CONFIG_ENTRY_ID,
)


def _request(flow_id, entry_id, source="reauth"):
    return {"flow_id": flow_id, "context": {"source": source, "entry_id": entry_id}}


class Flows:
    def __init__(self, progress):
        self.progress = list(progress)
        self.listeners = []

    def async_progress_by_handler(self, handler):
        assert handler == "esphome"
        return list(self.progress)

    def async_abort(self, flow_id):
        self.progress = [flow for flow in self.progress if flow["flow_id"] != flow_id]

    def async_subscribe_flow(self, listener):
        self.listeners.append(listener)
        return lambda: self.listeners.remove(listener)


def _system(monkeypatch, progress=()):
    started = []

    def knob(name):
        return SimpleNamespace(
            entry_id=name,
            data={
                CONF_S3_CONFIG_ENTRY_ID: f"{name}-s3",
                CONF_BRIDGE_REGISTRATION_ENTITY: f"text.{name}",
            },
            options={},
            async_start_reauth=lambda _hass: started.append(name),
        )

    flows = Flows(progress)
    entries = [knob("office"), knob("kids")]
    hass = SimpleNamespace(
        loop=SimpleNamespace(call_soon=lambda function, *args: function(*args)),
        config_entries=SimpleNamespace(
            flow=flows, async_entries=lambda domain, include_ignore=True: entries
        )
    )
    monkeypatch.setattr(
        repair_watch,
        "bridge_config_entry_id",
        lambda _hass, entry: f"{entry.entry_id}-bridge",
    )
    return hass, flows, started


def test_new_key_requests_become_one_repair(monkeypatch):
    hass, flows, started = _system(monkeypatch)
    repair_watch.async_watch(hass)
    assert started == []
    flows.progress = [_request("f1", "office-s3"), _request("f2", "office-bridge")]
    flows.listeners[0]("added", "f1")
    assert started == ["office"]
    assert flows.progress == []


def test_requests_from_before_the_start_are_replaced(monkeypatch):
    hass, flows, started = _system(monkeypatch, [_request("f1", "kids-bridge")])
    repair_watch.async_watch(hass)
    assert started == ["kids"] and flows.progress == []


def test_other_esphome_devices_keep_their_requests(monkeypatch):
    foreign = [_request("f1", "door-sensor"), _request("f2", "office-s3", "zeroconf")]
    hass, flows, started = _system(monkeypatch, foreign)
    repair_watch.async_watch(hass)
    flows.listeners[0]("added", "f1")
    flows.listeners[0]("removed", "f1")
    assert started == [] and flows.progress == foreign


def test_bridge_missing_in_the_registry_still_repairs_the_display(monkeypatch):
    hass, flows, started = _system(monkeypatch, [_request("f1", "office-s3")])

    def unavailable(_hass, _entry):
        raise repair_watch.HomeAssistantError("gone")

    monkeypatch.setattr(repair_watch, "bridge_config_entry_id", unavailable)
    repair_watch.async_watch(hass)
    assert started == ["office"] and flows.progress == []
