"""4.1 knob catalog in Home Assistant: one-time migration and mirror (E2).

The knob owns the catalog. Home Assistant migrates the V4 approval options
into it once (Music Assistant resolves library URIs to Spotify URIs, see
``catalog.migrate_options``) and afterwards only reads it back for display.
The V4 options stay untouched, so a V4 firmware still finds them.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify
import voluptuous as vol

from . import catalog
from .const import CONF_MA_CONFIG_ENTRY_ID, CONF_S3_CONFIG_ENTRY_ID, DOMAIN, LIBRARY_SELECTION_LIMIT

_LOGGER = logging.getLogger(__name__)

SERVICE_MIGRATE_CATALOG = "migrate_catalog"
SERVICE_GET_CATALOG = "get_catalog"
IMPORT_ACTION = "pw_catalog_import"
EXPORT_ACTION = "pw_catalog_export"
STORE_VERSION = 1
STORE_KEY = f"{DOMAIN}.catalog_migration"
AUTO_WAIT_SECONDS = 30
AUTO_ATTEMPTS = 20


def _value(entry: Any, key: str) -> Any:
    return entry.options.get(key, entry.data.get(key))


def s3_action(hass: HomeAssistant, entry: Any, action: str) -> str | None:
    """ESPHome service name of a 4.1 S3 action, or None (V4 firmware/offline)."""
    s3_entry = hass.config_entries.async_get_entry(_value(entry, CONF_S3_CONFIG_ENTRY_ID))
    device_name = s3_entry.data.get("device_name") if s3_entry is not None else None
    if not isinstance(device_name, str) or not device_name:
        return None
    service = f"{slugify(device_name)}_{action}"
    return service if hass.services.has_service("esphome", service) else None


async def async_export(hass: HomeAssistant, entry: Any) -> dict[str, Any]:
    """Read the knob catalog (mirror for display)."""
    service = s3_action(hass, entry, EXPORT_ACTION)
    if service is None:
        raise HomeAssistantError("The knob firmware has no 4.1 catalog (update the knob)")
    response = await hass.services.async_call(
        "esphome", service, {}, blocking=True, return_response=True,
    )
    data = response or {}
    for key in ("response", "service_response"):
        if isinstance(data.get(key), dict):
            data = data[key]
    return {"mode": data.get("mode", ""), "items": catalog.loads(str(data.get("catalog", "")))}


def _mass(hass: HomeAssistant, entry: Any) -> Any:
    ma_entry = hass.config_entries.async_get_entry(_value(entry, CONF_MA_CONFIG_ENTRY_ID))
    mass = getattr(getattr(ma_entry, "runtime_data", None), "mass", None)
    if mass is None:
        raise HomeAssistantError("Music Assistant is not loaded")
    return mass


async def async_migrate(hass: HomeAssistant, entry: Any, *, dry_run: bool = False) -> dict[str, Any]:
    """Migrate the V4 approvals of one knob into its catalog."""
    mass = _mass(hass, entry)
    ma_entry_id = _value(entry, CONF_MA_CONFIG_ENTRY_ID)

    async def resolve(uri: str) -> catalog.Resolved | None:
        return await catalog.resolve_with_mass(mass, uri)

    async def list_library(category: str) -> list[str]:
        response = await hass.services.async_call(
            "music_assistant", "get_library",
            {"config_entry_id": ma_entry_id, "media_type": category,
             "offset": 0, "limit": LIBRARY_SELECTION_LIMIT},
            blocking=True, return_response=True,
        )
        items = (response or {}).get("items", [])
        return [item["uri"] for item in items if isinstance(item, dict) and item.get("uri")]

    options = {**entry.data, **entry.options}
    result = await catalog.migrate_options(options, resolve, list_library)
    summary = {**result.summary, "pushed": False, "catalog": catalog.dumps(result.items)}
    if dry_run or not result.items:
        return summary
    service = s3_action(hass, entry, IMPORT_ACTION)
    if service is None:
        raise HomeAssistantError("The knob firmware has no 4.1 catalog (update the knob)")
    await hass.services.async_call("esphome", service, {"catalog": summary["catalog"]}, blocking=True)
    summary["pushed"] = True
    return summary


def _store(hass: HomeAssistant) -> Store:
    return Store(hass, STORE_VERSION, STORE_KEY)


async def async_auto_migrate(hass: HomeAssistant, entry: Any) -> None:
    """Once per knob: migrate when the knob runs 4.1 and its catalog is empty."""
    store = _store(hass)
    done = await store.async_load() or {}
    if done.get(entry.entry_id):
        return
    for _ in range(AUTO_ATTEMPTS):
        if s3_action(hass, entry, EXPORT_ACTION) and s3_action(hass, entry, IMPORT_ACTION):
            break
        await asyncio.sleep(AUTO_WAIT_SECONDS)
    else:
        return  # V4 firmware: try again on the next setup
    try:
        current = await async_export(hass, entry)
        summary = {"items": 0, "pushed": False, "kept_existing": True}
        if not current["items"]:
            summary = await async_migrate(hass, entry)
    except HomeAssistantError as err:
        _LOGGER.warning("PassionWave catalog migration postponed: %s", err)
        return
    done[entry.entry_id] = {k: v for k, v in summary.items() if k != "catalog"}
    await store.async_save(done)
    _LOGGER.info("PassionWave catalog migration for %s: %s", entry.title, done[entry.entry_id])


def async_register_services(hass: HomeAssistant, get_entry: Any) -> None:
    schema = vol.Schema({vol.Required("config_entry_id"): str, vol.Optional("dry_run", default=False): bool})

    async def migrate(call: ServiceCall) -> ServiceResponse:
        entry = get_entry(hass, call.data["config_entry_id"])
        summary = await async_migrate(hass, entry, dry_run=call.data.get("dry_run", False))
        summary["catalog"] = json.loads(summary["catalog"])
        return summary

    async def get(call: ServiceCall) -> ServiceResponse:
        return await async_export(hass, get_entry(hass, call.data["config_entry_id"]))

    hass.services.async_register(DOMAIN, SERVICE_MIGRATE_CATALOG, migrate, schema=schema,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_GET_CATALOG, get,
                                 schema=vol.Schema({vol.Required("config_entry_id"): str}),
                                 supports_response=SupportsResponse.ONLY)
