"""PW-HA-012/013 with Home Assistant's real flow manager and issue registry."""

import asyncio
from types import MappingProxyType
from unittest.mock import AsyncMock, patch

from homeassistant import config_entries, loader
from homeassistant.components.esphome import config_flow as esphome_flow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    frame,
    issue_registry as ir,
)

from custom_components.passion_wave import config_flow, repair_watch


def _entry(domain, entry_id, unique_id, data, version):
    return config_entries.ConfigEntry(
        domain=domain,
        entry_id=entry_id,
        unique_id=unique_id,
        data=data,
        options={},
        title=entry_id,
        version=version,
        minor_version=1,
        source="user",
        discovery_keys=MappingProxyType({}),
        subentries_data=(),
    )


def _open(hass):
    return [
        (flow["handler"], flow["step_id"], flow["context"]["source"])
        for flow in hass.config_entries.flow.async_progress()
    ]


async def _scenario(path):
    hass = HomeAssistant(path)
    frame.async_setup(hass)
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    registries = (ar, dr, er, ir)
    for registry in registries:
        if hasattr(registry, "async_setup"):
            registry.async_setup(hass)
    for registry in registries:
        await registry.async_load(hass)

    key = {"port": 6053, "password": "", "noise_psk": "old"}
    for entry in (
        _entry("esphome", "s3", "44:bd:8d:6e:a0:24", {"host": "s3", "device_name": "s3", **key}, 1),
        _entry("esphome", "bridge", "48:3f:da:d2:a7:ac", {"host": "b", "device_name": "b", **key}, 1),
        _entry("esphome", "door", "48:3f:da:00:00:01", {"host": "d", "device_name": "d", **key}, 1),
        _entry(
            "passion_wave",
            "knob",
            "rotaryknob_44:bd:8d:6e:a0:24",
            {"s3_config_entry_id": "s3", "bridge_registration_entity": "text.registration"},
            4,
        ),
    ):
        hass.config_entries._entries[entry.entry_id] = entry
    er.async_get(hass).async_get_or_create(
        "text",
        "esphome",
        "registration",
        config_entry=hass.config_entries.async_get_entry("bridge"),
        suggested_object_id="registration",
    )

    async def ask_for_key(self, _entry_data):
        return self.async_show_form(step_id="reauth_confirm")

    with (
        patch.object(config_entries, "_load_integration", AsyncMock()),
        patch.object(
            config_entries, "_support_single_config_entry_only", AsyncMock(return_value=False)
        ),
        patch.object(esphome_flow.EsphomeFlowHandler, "async_step_reauth", ask_for_key),
        patch.object(config_flow, "async_discover_endpoints", AsyncMock(return_value=[])),
    ):
        repair_watch.async_watch(hass)
        for entry_id in ("s3", "bridge", "door"):  # each processor rejects its key
            hass.config_entries.async_get_entry(entry_id).async_start_reauth(hass)
        await hass.async_block_till_done()
        await hass.async_block_till_done()
        flows = sorted(_open(hass))
        issues = sorted(issue.issue_id for issue in ir.async_get(hass).issues.values())
        repair = next(
            flow["flow_id"]
            for flow in hass.config_entries.flow.async_progress()
            if flow["handler"] == "passion_wave"
        )
        answer = await hass.config_entries.flow.async_configure(repair, {})
    await hass.async_stop(force=True)
    return flows, issues, answer


def test_the_owner_sees_one_request_for_the_knob(tmp_path):
    flows, issues, answer = asyncio.run(_scenario(str(tmp_path)))
    assert flows == [
        ("esphome", "reauth_confirm", "reauth"),  # the door sensor is not ours
        ("passion_wave", "repair", "reauth"),
    ]
    # No ESPHome notice for our processors is left under "Repairs" either.
    assert issues == [
        "config_entry_reauth_esphome_door",
        "config_entry_reauth_passion_wave_knob",
    ]
    # The knob is offline: the request stays open with a clear reason.
    assert answer["errors"] == {"base": "pair_incomplete"}
