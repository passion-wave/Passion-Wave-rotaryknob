"""4.1 catalog sync in HA: migration push, mirror and the one-time auto run."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.passion_wave import catalog, catalog_sync

SPOTIFY = "spotify:playlist:37i9dQZF1DXaIrEwuQ3hyy"


class FakeServices:
    def __init__(self, available, knob_catalog=""):
        self.available = set(available)
        self.knob_catalog = knob_catalog
        self.calls = []

    def has_service(self, domain, service):
        return (domain, service) in self.available

    async def async_call(self, domain, service, data, blocking=False, return_response=False):
        self.calls.append((domain, service, data))
        if service.endswith("pw_catalog_import"):
            self.knob_catalog = data["catalog"]
            return None
        if service.endswith("pw_catalog_export"):
            return {"catalog": self.knob_catalog, "mode": "music_assistant"}
        if service == "get_library":
            return {"items": [{"uri": "library://playlist/1"}, {"uri": "library://playlist/2"}]}
        raise AssertionError(service)


def make(options, services, mappings=None):
    def item(uri):
        spotify = (mappings or {}).get(uri)
        return SimpleNamespace(
            name=f"Name {uri[-1]}", media_type=SimpleNamespace(value="playlist"),
            provider_mappings=[SimpleNamespace(provider_domain="spotify", item_id=spotify)] if spotify else [])

    async def get_item_by_uri(uri):
        return item(uri)

    mass = SimpleNamespace(music=SimpleNamespace(get_item_by_uri=get_item_by_uri),
                           get_media_item_image_url=lambda _i: "https://i.scdn.co/image/a")
    entries = {
        "s3": SimpleNamespace(data={"device_name": "passionwave-knob"}),
        "ma": SimpleNamespace(runtime_data=SimpleNamespace(mass=mass)),
    }
    hass = SimpleNamespace(services=services,
                           config_entries=SimpleNamespace(async_get_entry=lambda eid: entries.get(eid)))
    entry = SimpleNamespace(entry_id="e1", title="Knob", data={"s3_config_entry_id": "s3",
                            "music_assistant_config_entry_id": "ma"}, options=options)
    return hass, entry


V41 = {("esphome", "passionwave_knob_pw_catalog_import"), ("esphome", "passionwave_knob_pw_catalog_export")}


def test_migrate_pushes_resolved_catalog_to_the_knob():
    services = FakeServices(V41)
    hass, entry = make({"visible_playlists": ["library://playlist/1", "library://playlist/2"]}, services,
                       {"library://playlist/1": "37i9dQZF1DXaIrEwuQ3hyy"})
    summary = asyncio.run(catalog_sync.async_migrate(hass, entry))
    assert summary["pushed"] and summary["items"] == 2 and summary["music_assistant_only"] == 1
    items = catalog.loads(services.knob_catalog)
    assert [i["id"] for i in items] == [SPOTIFY, "ma:library://playlist/2"]
    exported = asyncio.run(catalog_sync.async_export(hass, entry))
    assert exported["mode"] == "music_assistant" and exported["items"] == items


def test_dry_run_and_all_except_do_not_push():
    services = FakeServices(V41)
    hass, entry = make({"playlist_approval_mode": "allow_all_except",
                        "excluded_playlists": ["library://playlist/2"]}, services)
    summary = asyncio.run(catalog_sync.async_migrate(hass, entry, dry_run=True))
    assert not summary["pushed"] and json.loads(summary["catalog"])["items"][0]["id"] == "ma:library://playlist/1"
    assert services.knob_catalog == ""


def test_v4_firmware_without_actions_is_reported():
    hass, entry = make({"visible_playlists": ["library://playlist/1"]}, FakeServices(set()))
    with pytest.raises(HomeAssistantError):
        asyncio.run(catalog_sync.async_export(hass, entry))
    with pytest.raises(HomeAssistantError):
        asyncio.run(catalog_sync.async_migrate(hass, entry))


class FakeStore:
    data = None

    def __init__(self, *_args):
        pass

    async def async_load(self):
        return FakeStore.data

    async def async_save(self, data):
        FakeStore.data = data


@pytest.mark.parametrize("existing", ["", catalog.dumps([{"id": SPOTIFY, "kind": "playlist", "title": "Eigene"}])])
def test_auto_migration_runs_once_and_keeps_a_parent_catalog(existing):
    FakeStore.data = None
    services = FakeServices(V41, existing)
    hass, entry = make({"visible_playlists": ["library://playlist/1"]}, services,
                       {"library://playlist/1": "37i9dQZF1DXaIrEwuQ3hyy"})
    with patch.object(catalog_sync, "Store", FakeStore):
        asyncio.run(catalog_sync.async_auto_migrate(hass, entry))
        first = services.knob_catalog
        services.knob_catalog = ""  # parents empty the list later: no second migration
        asyncio.run(catalog_sync.async_auto_migrate(hass, entry))
    assert services.knob_catalog == ""
    if existing:
        assert first == existing and FakeStore.data["e1"]["kept_existing"]
    else:
        assert catalog.loads(first)[0]["title"] == "Name 1" and FakeStore.data["e1"]["pushed"]


def test_auto_migration_waits_for_4_1_firmware():
    FakeStore.data = None
    hass, entry = make({"visible_playlists": ["library://playlist/1"]}, FakeServices(set()))
    with patch.object(catalog_sync, "Store", FakeStore), patch.object(catalog_sync, "AUTO_ATTEMPTS", 2), \
            patch.object(catalog_sync, "AUTO_WAIT_SECONDS", 0):
        asyncio.run(catalog_sync.async_auto_migrate(hass, entry))
    assert FakeStore.data is None


# --------------------------------------------------- parent PIN from HA --

class PinServices(FakeServices):
    async def async_call(self, domain, service, data, blocking=False, return_response=False):
        self.calls.append((domain, service, data))


def pin_flow(available):
    from custom_components.passion_wave.config_flow import PassionWaveOptionsFlow

    services = PinServices(available)
    hass, entry = make({}, services)
    flow = PassionWaveOptionsFlow(entry)
    flow.hass = hass
    return flow, services


PIN_ACTION = ("esphome", "passionwave_knob_pw_set_parent_pin")


def test_options_menu_offers_the_parent_pin():
    flow, _ = pin_flow({PIN_ACTION})
    result = asyncio.run(flow.async_step_init())
    assert result["type"] == "menu"
    assert result["menu_options"] == ["connection", "parent_pin"]


def test_parent_pin_is_sent_to_the_knob():
    flow, services = pin_flow({PIN_ACTION})
    with patch.object(flow, "async_create_entry", side_effect=lambda data: {"type": "create_entry", "data": data}):
        result = asyncio.run(flow.async_step_parent_pin({"pin": "4711", "pin_confirm": "4711"}))
    assert result["type"] == "create_entry"
    assert services.calls == [("esphome", "passionwave_knob_pw_set_parent_pin", {"pin": "4711"})]


@pytest.mark.parametrize(
    ("pin", "confirm", "field", "error"),
    [("12a4", "12a4", "pin", "pin_format"), ("123", "123", "pin", "pin_format"),
     ("123456789", "123456789", "pin", "pin_format"), ("4711", "4712", "pin_confirm", "pin_mismatch")],
)
def test_parent_pin_rejects_bad_input_without_calling_the_knob(pin, confirm, field, error):
    flow, services = pin_flow({PIN_ACTION})
    result = asyncio.run(flow.async_step_parent_pin({"pin": pin, "pin_confirm": confirm}))
    assert result["step_id"] == "parent_pin"
    assert result["errors"] == {field: error}
    assert services.calls == []


def test_parent_pin_needs_4_1_firmware():
    flow, services = pin_flow(V41)
    result = asyncio.run(flow.async_step_parent_pin({"pin": "4711", "pin_confirm": "4711"}))
    assert result["errors"] == {"base": "pin_unsupported"}
    assert services.calls == []
