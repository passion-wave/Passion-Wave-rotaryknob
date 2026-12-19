"""Tests for the sole customer-facing dual-MCU firmware update."""

import asyncio
from types import SimpleNamespace

import pytest

from homeassistant.exceptions import HomeAssistantError

import custom_components.passion_wave.update as update_module
from custom_components.passion_wave.update import PassionWaveFirmwareUpdate


def _entity() -> PassionWaveFirmwareUpdate:
    entry = SimpleNamespace(
        unique_id="rotaryknob_20:6e:f1:00:00:01",
        entry_id="entry",
        title="PassionWave RotaryKnob",
    )
    entity = PassionWaveFirmwareUpdate(entry)
    entity._target_version = "3.0.0-beta.18"
    entity.async_write_ha_state = lambda: None

    async def save_job():
        return None

    async def transports():
        return None

    entity._save_job = save_job
    entity._wait_for_transports = transports
    entity._both_internal_actions_available = lambda: False
    entity._disable_legacy_sources = lambda: None

    async def resync():
        return None

    entity._resync_bridge_after_s3 = resync
    return entity


def test_update_installs_bridge_before_s3():
    entity = _entity()
    calls = []

    async def install_endpoint(index, target):
        calls.append((index, target))

    entity._install_endpoint = install_endpoint
    asyncio.run(entity._async_run_job())

    assert calls == [
        (0, "3.0.0-beta.18"),
        (1, "3.0.0-beta.18"),
    ]
    assert entity._phase == "complete"
    assert entity._attr_update_percentage == 100


def test_bridge_failure_stops_before_s3():
    entity = _entity()
    calls = []
    entity._installed_versions = lambda: (
        "3.0.0-beta.15",
        "3.0.0-beta.15",
    )

    async def install_endpoint(index, target):
        calls.append((index, target))
        if index == 0:
            raise RuntimeError("bridge failed")

    entity._install_endpoint = install_endpoint
    asyncio.run(entity._async_run_job())

    assert calls == [(0, "3.0.0-beta.18")]
    assert entity._phase == "failed"
    assert entity._last_error == "bridge failed"


def test_failed_job_reconciles_when_both_processors_reached_target():
    entity = _entity()
    entity._installed_versions = lambda: (
        "3.0.0-beta.18",
        "3.0.0-beta.18",
    )
    entity._both_internal_actions_available = lambda: True
    disabled = []
    entity._disable_legacy_sources = lambda: disabled.append(True)

    assert entity._reconcile_completed_target()
    assert entity._phase == "complete"
    assert entity._target_version is None
    assert entity._last_error is None
    assert not entity._attr_in_progress
    assert entity._attr_update_percentage == 100
    assert disabled == [True]


def test_failed_job_does_not_reconcile_a_mixed_pair():
    entity = _entity()
    entity._installed_versions = lambda: (
        "3.0.0-beta.18",
        "3.0.0-beta.15",
    )

    assert not entity._reconcile_completed_target()
    assert entity._target_version == "3.0.0-beta.18"


def test_manifests_are_read_right_after_setup_not_after_scan_interval(monkeypatch):
    entity = _entity()
    entity._target_version = None
    refreshes = []

    class EmptyStore:
        def __init__(self, *args):
            pass

        async def async_load(self):
            return None

    async def added(self):
        return None

    monkeypatch.setattr(update_module, "Store", EmptyStore)
    monkeypatch.setattr(
        update_module.PassionWaveEntity, "async_added_to_hass", added, raising=False
    )
    tasks = []
    entity.hass = SimpleNamespace(
        async_create_task=lambda coro, name=None: tasks.append(coro)
    )
    listeners = {}
    monkeypatch.setattr(
        update_module,
        "async_dispatcher_connect",
        lambda hass, signal, listener: listeners.setdefault(signal, listener),
    )
    monkeypatch.setattr(
        update_module, "_endpoint_entry_ids", lambda hass, entry: ("bridge", "s3")
    )
    synced = []

    async def sync(entry_id):
        synced.append(entry_id)

    entity._sync_bridge_integration_version = sync
    entity.async_on_remove = lambda unsubscribe: None
    entity.async_schedule_update_ha_state = (
        lambda force_refresh=False: refreshes.append(force_refresh)
    )
    asyncio.run(entity.async_added_to_hass())

    assert refreshes == [True]
    # PW-HA-013: a new version name reaches the knob without a restart.
    listeners[update_module.SIGNAL_VERSION_CHANGED]()
    asyncio.run(tasks.pop())
    assert synced == ["bridge"]


def test_manifest_versions_must_match():
    entity = _entity()
    entity._manifest_versions = ("3.0.0-beta.18", "3.0.0-beta.15")
    assert entity.latest_version is None

    entity._manifest_versions = ("3.0.0-beta.18", "3.0.0-beta.18")
    assert entity.latest_version == "3.0.0-beta.18"


def test_mixed_pair_can_upgrade_but_not_downgrade_newer_processor():
    entity = _entity()
    entity._installed_versions = lambda: (
        "3.0.0-beta.15",
        "3.0.0-beta.18",
    )

    assert entity.version_is_newer("3.0.0-beta.18", "mixed")
    assert not entity.version_is_newer("3.0.0-beta.15", "mixed")


def test_legacy_transport_is_refreshed_before_install():
    entity = _entity()
    state = SimpleNamespace(
        state="off", attributes={"latest_version": "3.0.0-beta.15"}
    )
    calls = []

    class Services:
        async def async_call(self, domain, service, data, *, blocking):
            calls.append((domain, service, data, blocking))
            state.attributes["latest_version"] = "3.0.0-beta.18"

    entity.hass = SimpleNamespace(
        services=Services(), states=SimpleNamespace(get=lambda entity_id: state)
    )

    asyncio.run(
        entity._refresh_legacy_source(
            "update.bridge_firmware", "3.0.0-beta.18"
        )
    )

    assert calls == [
        (
            "homeassistant",
            "update_entity",
            {"entity_id": "update.bridge_firmware"},
            True,
        )
    ]


def test_legacy_transport_rejects_stale_manifest(monkeypatch):
    entity = _entity()
    state = SimpleNamespace(
        state="off", attributes={"latest_version": "3.0.0-beta.15"}
    )

    class Services:
        async def async_call(self, domain, service, data, *, blocking):
            return None

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_wait)
    entity.hass = SimpleNamespace(
        services=Services(), states=SimpleNamespace(get=lambda entity_id: state)
    )

    with pytest.raises(
        HomeAssistantError,
        match=(
            "update.bridge_firmware advertises 3.0.0-beta.15 "
            "instead of 3.0.0-beta.18"
        ),
    ):
        asyncio.run(
            entity._refresh_legacy_source(
                "update.bridge_firmware", "3.0.0-beta.18"
            )
        )


def test_disabled_legacy_transport_is_reactivated_for_beta19(monkeypatch):
    entity = _entity()
    calls = []
    states = {}
    registry_entry = SimpleNamespace(
        disabled_by=update_module.er.RegistryEntryDisabler.INTEGRATION
    )

    class Registry:
        def async_get(self, entity_id):
            return registry_entry

        def async_update_entity(self, entity_id, **changes):
            calls.append(("enable", entity_id, changes))

    class ConfigEntries:
        async def async_reload(self, entry_id):
            calls.append(("reload", entry_id))
            states["update.bridge_firmware"] = SimpleNamespace(state="off")

    entity.hass = SimpleNamespace(
        config_entries=ConfigEntries(),
        loop=SimpleNamespace(time=lambda: 0),
        states=SimpleNamespace(get=states.get),
    )
    monkeypatch.setattr(update_module.er, "async_get", lambda hass: Registry())
    monkeypatch.setattr(
        update_module,
        "_legacy_update_entities",
        lambda hass, entry: ("update.bridge_firmware", "update.s3_firmware"),
    )
    monkeypatch.setattr(
        update_module,
        "_firmware_status_entities",
        lambda hass, entry: (None, None),
    )
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )

    result = asyncio.run(entity._prepare_legacy_source(0))

    assert result == "update.bridge_firmware"
    assert calls == [
        ("enable", "update.bridge_firmware", {"disabled_by": None}),
        ("reload", "bridge_entry"),
    ]


def test_legacy_endpoint_refreshes_before_install(monkeypatch):
    entity = _entity()
    calls = []

    class Services:
        async def async_call(self, domain, service, data, *, blocking):
            calls.append((domain, service, data["entity_id"]))

        def has_service(self, domain, service):
            return False

    class ConfigEntries:
        async def async_reload(self, entry_id):
            calls.append(("reload", entry_id))

    async def refresh(entity_id, target):
        calls.append(("refresh", entity_id, target))

    async def prepare(index):
        return ("update.bridge_firmware", "update.s3_firmware")[index]

    async def wait_for_version(entry_id, target, **kwargs):
        del kwargs
        calls.append(("verify", entry_id, target))

    async def rehydrate(hass, entry):
        del hass, entry
        calls.append(("rehydrate",))
        return True

    entity.hass = SimpleNamespace(
        services=Services(), config_entries=ConfigEntries()
    )
    entity._device_version = lambda entry_id: "3.0.0-beta.15"
    entity._service_name = lambda entry_id, action=None: None
    entity._legacy_source_available = lambda entity_id: True
    entity._refresh_legacy_source = refresh
    entity._prepare_legacy_source = prepare
    entity._wait_for_version = wait_for_version
    monkeypatch.setattr(
        update_module, "async_rehydrate_runtime_snapshot", rehydrate
    )
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )
    monkeypatch.setattr(
        update_module,
        "_legacy_update_entities",
        lambda hass, entry: ("update.bridge_firmware", "update.s3_firmware"),
    )
    monkeypatch.setattr(
        update_module,
        "_firmware_status_entities",
        lambda hass, entry: (None, None),
    )

    asyncio.run(entity._install_endpoint(0, "3.0.0-beta.18"))

    assert calls == [
        ("refresh", "update.bridge_firmware", "3.0.0-beta.18"),
        ("update", "install", "update.bridge_firmware"),
        ("verify", "bridge_entry", "3.0.0-beta.18"),
        ("reload", "bridge_entry"),
        ("rehydrate",),
    ]


def test_legacy_endpoint_verifies_an_install_already_in_progress(monkeypatch):
    entity = _entity()
    calls = []

    class Services:
        async def async_call(self, domain, service, data, *, blocking):
            calls.append((domain, service, data["entity_id"]))
            raise HomeAssistantError(
                "Update installation already in progress for update.s3_firmware"
            )

        def has_service(self, domain, service):
            return False

    async def refresh(entity_id, target):
        calls.append(("refresh", entity_id, target))

    async def prepare(index):
        return ("update.bridge_firmware", "update.s3_firmware")[index]

    async def wait_for_version(entry_id, target, **kwargs):
        del kwargs
        calls.append(("verify", entry_id, target))

    entity.hass = SimpleNamespace(services=Services())
    entity._device_version = lambda entry_id: "3.0.0-beta.15"
    entity._service_name = lambda entry_id, action=None: None
    entity._legacy_source_available = lambda entity_id: True
    entity._refresh_legacy_source = refresh
    entity._prepare_legacy_source = prepare
    entity._wait_for_version = wait_for_version
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )
    monkeypatch.setattr(
        update_module,
        "_legacy_update_entities",
        lambda hass, entry: ("update.bridge_firmware", "update.s3_firmware"),
    )
    monkeypatch.setattr(
        update_module,
        "_firmware_status_entities",
        lambda hass, entry: (None, None),
    )

    asyncio.run(entity._install_endpoint(1, "3.0.0-beta.18"))

    assert calls == [
        ("refresh", "update.s3_firmware", "3.0.0-beta.18"),
        ("update", "install", "update.s3_firmware"),
        ("verify", "s3_entry", "3.0.0-beta.18"),
    ]


def test_job_resyncs_bridge_after_s3_update():
    # beta.8 (13.12.2026): after the coordinated update the rebooted S3
    # showed integration "nicht verfügbar"; the version was synced to the
    # Bridge before the S3 rebooted and never sent again.
    entity = _entity()
    calls = []

    async def install_endpoint(index, target):
        calls.append((index, target))

    async def resync():
        calls.append("resync")

    entity._install_endpoint = install_endpoint
    entity._resync_bridge_after_s3 = resync
    asyncio.run(entity._async_run_job())

    assert calls == [(0, "3.0.0-beta.18"), (1, "3.0.0-beta.18"), "resync"]
    assert entity._phase == "complete"


def test_resync_waits_for_s3_link_then_sends_version(monkeypatch):
    entity = _entity()
    calls = []
    link = iter(["off", "off", "on"])

    class States:
        def get(self, entity_id):
            assert entity_id == "binary_sensor.bridge_s3_link"
            state = next(link)
            calls.append(("link", state))
            return SimpleNamespace(state=state)

    class Services:
        async def async_call(self, domain, service, data, *, blocking):
            calls.append((domain, service, data))

        def has_service(self, domain, service):
            return True

    async def rehydrate(hass, entry):
        del hass, entry
        calls.append(("rehydrate",))
        return True

    async def no_sleep(seconds):
        return None

    entity.hass = SimpleNamespace(services=Services(), states=States())
    entity._service_name = lambda entry_id, action=None: f"{entry_id}_{action}"
    del entity._resync_bridge_after_s3
    monkeypatch.setattr(update_module.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(
        update_module, "async_rehydrate_runtime_snapshot", rehydrate
    )
    monkeypatch.setattr(
        update_module,
        "entity_by_original_name",
        lambda hass, entry_id, name: (
            "binary_sensor.bridge_s3_link"
            if (entry_id, name) == ("bridge_entry", "S3 Link Connected")
            else None
        ),
    )
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )

    asyncio.run(entity._resync_bridge_after_s3())

    assert calls == [
        ("link", "off"),
        ("link", "off"),
        ("link", "on"),
        ("esphome", "bridge_entry_passion_wave_receive_integration_version",
         {"version": update_module.integration_version()}),
        ("rehydrate",),
    ]


def test_resync_without_link_entity_sends_version_at_once(monkeypatch):
    entity = _entity()
    calls = []

    class Services:
        async def async_call(self, domain, service, data, *, blocking):
            calls.append(service)

        def has_service(self, domain, service):
            return True

    async def rehydrate(hass, entry):
        calls.append("rehydrate")
        return True

    entity.hass = SimpleNamespace(
        services=Services(), states=SimpleNamespace(get=lambda entity_id: None)
    )
    entity._service_name = lambda entry_id, action=None: f"{entry_id}_{action}"
    del entity._resync_bridge_after_s3
    monkeypatch.setattr(
        update_module, "async_rehydrate_runtime_snapshot", rehydrate
    )
    monkeypatch.setattr(
        update_module, "entity_by_original_name", lambda hass, entry_id, name: None
    )
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )

    asyncio.run(entity._resync_bridge_after_s3())

    assert calls == [
        "bridge_entry_passion_wave_receive_integration_version",
        "rehydrate",
    ]


def test_clean_pre_beta19_device_returns_actionable_recovery(monkeypatch):
    entity = _entity()

    class Services:
        def has_service(self, domain, service):
            return (domain, service) == ("esphome", "bridge_install")

    async def prepare(index):
        del index
        return None

    entity.hass = SimpleNamespace(services=Services())
    entity._device_version = lambda entry_id: "3.0.0-beta.16"
    entity._service_name = lambda entry_id, action=None: "bridge_install"
    entity._prepare_legacy_source = prepare
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )
    monkeypatch.setattr(
        update_module,
        "_firmware_status_entities",
        lambda hass, entry: (None, None),
    )

    with pytest.raises(HomeAssistantError, match="install Beta.19 once"):
        asyncio.run(entity._install_endpoint(0, "3.0.0-beta.19"))


def test_bridge_version_sync_retries_a_disconnected_action(monkeypatch):
    entity = _entity()
    calls = []

    class Services:
        def has_service(self, domain, service):
            return True

        async def async_call(self, domain, service, data, *, blocking):
            calls.append((domain, service, data, blocking))
            if len(calls) == 1:
                raise HomeAssistantError("Bridge is not connected")

    async def no_wait(seconds):
        calls.append(("sleep", seconds))

    entity.hass = SimpleNamespace(services=Services())
    entity._service_name = lambda entry_id, action=None: "bridge_version"
    monkeypatch.setattr(asyncio, "sleep", no_wait)

    asyncio.run(entity._sync_bridge_integration_version("bridge_entry"))

    assert calls == [
        (
            "esphome",
            "bridge_version",
            {"version": update_module.integration_version()},
            True,
        ),
        ("sleep", 2),
        (
            "esphome",
            "bridge_version",
            {"version": update_module.integration_version()},
            True,
        ),
    ]


def test_bridge_version_sync_timeout_does_not_fail_firmware(monkeypatch):
    entity = _entity()
    calls = []

    class Services:
        def has_service(self, domain, service):
            return True

        async def async_call(self, domain, service, data, *, blocking):
            calls.append("call")
            raise HomeAssistantError("Bridge is not connected")

    async def no_wait(seconds):
        calls.append(("sleep", seconds))

    entity.hass = SimpleNamespace(services=Services())
    entity._service_name = lambda entry_id, action=None: "bridge_version"
    monkeypatch.setattr(update_module, "VERSION_SYNC_ATTEMPTS", 2)
    monkeypatch.setattr(asyncio, "sleep", no_wait)

    asyncio.run(entity._sync_bridge_integration_version("bridge_entry"))

    assert calls == ["call", ("sleep", 2), "call"]


def test_install_awaits_the_job_instead_of_detaching_it(monkeypatch):
    entity = _entity()
    refreshed = []

    async def refresh(hass):
        refreshed.append(hass)

    monkeypatch.setattr(update_module, "async_refresh", refresh)
    entity._manifest_versions = ("3.0.0-beta.18", "3.0.0-beta.18")
    calls = []

    async def run_job(*, raise_on_failure=False):
        calls.append((raise_on_failure, entity._attr_in_progress))
        entity._attr_in_progress = False

    entity._async_run_job = run_job

    asyncio.run(entity.async_install(None, False))

    assert calls == [(True, True)]
    assert len(refreshed) == 1  # PW-HA-013: the new name goes to the Bridge


def test_install_failure_is_returned_to_home_assistant():
    entity = _entity()
    entity._installed_versions = lambda: (
        "3.0.0-beta.15",
        "3.0.0-beta.15",
    )

    async def install_endpoint(index, target):
        del index, target
        raise RuntimeError("manifest request failed")

    entity._install_endpoint = install_endpoint

    with pytest.raises(HomeAssistantError, match="manifest request failed"):
        asyncio.run(entity._async_run_job(raise_on_failure=True))

    assert entity._phase == "failed"
    assert not entity._attr_in_progress


def test_internal_transport_receives_target_and_is_verified(monkeypatch):
    entity = _entity()
    calls = []
    status_state = SimpleNamespace(
        state="idle", last_updated=1, attributes={}
    )

    class Services:
        def has_service(self, domain, service):
            return (domain, service) == ("esphome", "s3_install")

        async def async_call(self, domain, service, data, *, blocking):
            calls.append((domain, service, data, blocking))

    async def wait_for_start(index, target, entity_id, previous_state):
        calls.append(("start", index, target, entity_id, previous_state.state))

    async def wait_for_version(entry_id, target, **kwargs):
        calls.append(("verify", entry_id, target, kwargs))

    entity.hass = SimpleNamespace(
        services=Services(),
        states=SimpleNamespace(get=lambda entity_id: status_state),
    )
    entity._device_version = lambda entry_id: "3.0.0-beta.15"
    entity._service_name = lambda entry_id, action=None: "s3_install"
    entity._wait_for_transport_start = wait_for_start
    entity._wait_for_version = wait_for_version
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )
    monkeypatch.setattr(
        update_module,
        "_firmware_status_entities",
        lambda hass, entry: ("sensor.bridge_status", "sensor.s3_status"),
    )

    asyncio.run(entity._install_endpoint(1, "3.0.0-beta.18"))

    assert calls == [
        (
            "esphome",
            "s3_install",
            {"target_version": "3.0.0-beta.18"},
            True,
        ),
        (
            "start",
            1,
            "3.0.0-beta.18",
            "sensor.s3_status",
            "idle",
        ),
        (
            "verify",
            "s3_entry",
            "3.0.0-beta.18",
            {"index": 1, "status_entity": "sensor.s3_status"},
        ),
    ]


def test_fresh_manifest_error_is_reported_immediately(monkeypatch):
    entity = _entity()
    current_state = SimpleNamespace(
        state="manifest_error", last_updated=2, attributes={}
    )
    entity.hass = SimpleNamespace(
        loop=SimpleNamespace(time=lambda: 0),
        states=SimpleNamespace(get=lambda entity_id: current_state),
    )
    entity._device_version = lambda entry_id: "3.0.0-beta.17"
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )

    with pytest.raises(HomeAssistantError, match="could not download"):
        asyncio.run(
            entity._wait_for_transport_start(
                0,
                "3.0.0-beta.18",
                "sensor.bridge_status",
                SimpleNamespace(last_updated=1),
            )
        )


def test_fresh_checking_state_confirms_transport_start(monkeypatch):
    entity = _entity()
    current_state = SimpleNamespace(
        state="checking:3.0.0-beta.18", last_updated=2, attributes={}
    )
    entity.hass = SimpleNamespace(
        loop=SimpleNamespace(time=lambda: 0),
        states=SimpleNamespace(get=lambda entity_id: current_state),
    )
    entity._device_version = lambda entry_id: "3.0.0-beta.17"
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )

    asyncio.run(
        entity._wait_for_transport_start(
            1,
            "3.0.0-beta.18",
            "sensor.s3_status",
            SimpleNamespace(last_updated=1),
        )
    )


def test_silent_ota_reboot_hands_over_to_version_wait(monkeypatch):
    """beta.10: the S3 OTA blocks its main loop, so no status reaches Home
    Assistant; its first sign is the reboot. That must not fail the job."""
    entity = _entity()
    now = 0
    states = iter(
        [SimpleNamespace(state="idle", last_updated=1, attributes={})] * 60
        + [SimpleNamespace(state="unavailable", last_updated=3, attributes={})]
    )

    async def advance(seconds):
        nonlocal now
        now += seconds

    entity.hass = SimpleNamespace(
        loop=SimpleNamespace(time=lambda: now),
        states=SimpleNamespace(get=lambda entity_id: next(states)),
    )
    entity._device_version = lambda entry_id: "4.1.0-alpha.0+dev38"
    monkeypatch.setattr(asyncio, "sleep", advance)
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )

    asyncio.run(
        entity._wait_for_transport_start(
            1,
            "4.1.0-beta.9",
            "sensor.s3_status",
            SimpleNamespace(state="idle", last_updated=1),
        )
    )
    assert now == 60


def test_unavailable_before_the_call_is_not_a_reboot(monkeypatch):
    entity = _entity()
    now = 0

    async def advance(seconds):
        nonlocal now
        now += seconds

    class ConfigEntries:
        async def async_reload(self, entry_id):
            return None

    entity.hass = SimpleNamespace(
        config_entries=ConfigEntries(),
        loop=SimpleNamespace(time=lambda: now),
        states=SimpleNamespace(
            get=lambda entity_id: SimpleNamespace(
                state="unavailable", last_updated=1, attributes={}
            )
        ),
    )
    entity._device_version = lambda entry_id: "4.1.0-beta.8"
    monkeypatch.setattr(asyncio, "sleep", advance)
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )

    with pytest.raises(HomeAssistantError, match="did not confirm"):
        asyncio.run(
            entity._wait_for_transport_start(
                1,
                "4.1.0-beta.9",
                "sensor.s3_status",
                SimpleNamespace(state="unavailable", last_updated=1),
            )
        )
    assert now >= update_module.TRANSPORT_START_TIMEOUT_SECONDS


def test_silent_s3_download_fits_the_start_window():
    # 8 MB at a slow 64 kB/s is about 125 s; the window must outlast it.
    assert update_module.TRANSPORT_START_TIMEOUT_SECONDS >= 8_000_000 / 64_000


def test_fresh_idle_reloads_stale_device_version(monkeypatch):
    entity = _entity()
    reloaded = False
    calls = []
    current_state = SimpleNamespace(state="idle", last_updated=2, attributes={})

    class ConfigEntries:
        async def async_reload(self, entry_id):
            nonlocal reloaded
            calls.append(entry_id)
            reloaded = True

    entity.hass = SimpleNamespace(
        config_entries=ConfigEntries(),
        loop=SimpleNamespace(time=lambda: 0),
        states=SimpleNamespace(get=lambda entity_id: current_state),
    )
    entity._device_version = lambda entry_id: (
        "3.0.0-beta.18" if reloaded else "3.0.0-beta.17"
    )
    monkeypatch.setattr(
        update_module,
        "_endpoint_entry_ids",
        lambda hass, entry: ("bridge_entry", "s3_entry"),
    )

    asyncio.run(
        entity._wait_for_transport_start(
            1,
            "3.0.0-beta.18",
            "sensor.s3_status",
            SimpleNamespace(last_updated=1),
        )
    )

    assert calls == ["s3_entry"]


def test_version_wait_reloads_stale_device_metadata(monkeypatch):
    entity = _entity()
    now = 0
    reloaded = False
    calls = []

    class ConfigEntries:
        async def async_reload(self, entry_id):
            nonlocal reloaded
            calls.append(entry_id)
            reloaded = True

    async def advance(seconds):
        nonlocal now
        now += seconds

    entity.hass = SimpleNamespace(
        config_entries=ConfigEntries(),
        loop=SimpleNamespace(time=lambda: now),
        states=SimpleNamespace(get=lambda entity_id: SimpleNamespace(state="idle")),
    )
    entity._device_version = lambda entry_id: (
        "3.0.0-beta.18" if reloaded else "3.0.0-beta.17"
    )
    monkeypatch.setattr(asyncio, "sleep", advance)

    asyncio.run(
        entity._wait_for_version(
            "s3_entry",
            "3.0.0-beta.18",
            index=1,
            status_entity="sensor.s3_status",
        )
    )

    assert calls == ["s3_entry"]


def test_transport_progress_is_mapped_across_both_processors():
    entity = _entity()

    entity._apply_transport_progress(0, "ota_progress:50")
    assert entity._attr_update_percentage == 30

    entity._apply_transport_progress(1, "ota_progress:50")
    assert entity._attr_update_percentage == 75


def test_job_waits_until_both_processors_are_connected(monkeypatch):
    """4.1 beta.3 lab finding: the S3 slept, its action was still registered,
    the job updated the Bridge and then failed on the S3 (mixed pair)."""
    entry = SimpleNamespace(unique_id="u", entry_id="entry", title="Knob")
    entity = PassionWaveFirmwareUpdate(entry)
    s3_state = {"value": "unavailable"}
    sleeps = []

    def get(entity_id):
        value = "idle" if entity_id == "sensor.bridge_status" else s3_state["value"]
        return SimpleNamespace(state=value)

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        s3_state["value"] = "idle"  # the S3 wakes up

    class Loop:
        def time(self):
            return 0.0

    entity.hass = SimpleNamespace(states=SimpleNamespace(get=get), loop=Loop())
    entity._internal_action_available = lambda entry_id: True
    monkeypatch.setattr(update_module, "_endpoint_entry_ids", lambda hass, entry: ("b", "s"))
    monkeypatch.setattr(update_module, "_legacy_update_entities", lambda hass, entry: (None, None))
    monkeypatch.setattr(
        update_module,
        "_firmware_status_entities",
        lambda hass, entry: ("sensor.bridge_status", "sensor.s3_status"),
    )
    monkeypatch.setattr(update_module.asyncio, "sleep", fake_sleep)

    asyncio.run(entity._wait_for_transports())

    assert sleeps == [10]
