"""Give every device of one PassionWave system a link to the knob's web page.

Home Assistant shows a device's ``configuration_url`` as the "Visit" button.
The knob's web interface runs on the S3 (pw_web.h, port 80). ESPHome only
fills that field when the firmware carries its own ``web_server`` component,
which the knob does not, and it writes ``None`` back on every reconnect. The
integration therefore sets the link on the Orbit device, the S3 device and the
Bridge device, and restores it whenever the registry entry of one of them
changes.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_device_registry_updated_event

from .const import (
    CONF_BRIDGE_REGISTRATION_ENTITY,
    CONF_S3_CONFIG_ENTRY_ID,
    DOMAIN,
)


def web_interface_url(host: Any) -> str | None:
    """Build the knob's web address from the S3's ESPHome host."""
    if not isinstance(host, str):
        return None
    host = host.strip().rstrip(".")
    if not host or any(character in host for character in "/?#@ "):
        return None
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}/"


def _entry_value(entry: Any, key: str) -> Any:
    return entry.options.get(key, entry.data.get(key))


def _s3_host(hass: HomeAssistant, entry: Any) -> Any:
    s3_entry_id = _entry_value(entry, CONF_S3_CONFIG_ENTRY_ID)
    s3_entry = hass.config_entries.async_get_entry(s3_entry_id) if s3_entry_id else None
    return s3_entry.data.get("host") if s3_entry is not None else None


def linked_device_ids(hass: HomeAssistant, entry: Any) -> list[str]:
    """Return the Orbit, S3 and Bridge devices of one PassionWave system."""
    devices = dr.async_get(hass)
    found: list[str] = []
    orbit = devices.async_get_device_by_identifier(
        (DOMAIN, entry.unique_id or entry.entry_id), entry.entry_id
    )
    if orbit is not None:
        found.append(orbit.id)
    s3_entry_id = _entry_value(entry, CONF_S3_CONFIG_ENTRY_ID)
    if s3_entry_id:
        found.extend(
            device.id
            for device in dr.async_entries_for_config_entry(devices, s3_entry_id)
        )
    registration_entity = _entry_value(entry, CONF_BRIDGE_REGISTRATION_ENTITY)
    registration = (
        er.async_get(hass).async_get(registration_entity)
        if registration_entity
        else None
    )
    if registration is not None and registration.device_id:
        found.append(registration.device_id)
    return list(dict.fromkeys(found))


@callback
def async_apply_links(
    hass: HomeAssistant, entry: Any, device_ids: Iterable[str] | None = None
) -> str | None:
    """Write the link where it is missing or stale; return the link used."""
    url = web_interface_url(_s3_host(hass, entry))
    if url is None:
        return None
    devices = dr.async_get(hass)
    for device_id in device_ids if device_ids is not None else linked_device_ids(hass, entry):
        device = devices.async_get(device_id)
        if device is not None and device.configuration_url != url:
            devices.async_update_device(device_id, configuration_url=url)
    return url


@callback
def async_track_links(hass: HomeAssistant, entry: Any) -> Callable[[], None]:
    """Set the links now and restore them after ESPHome rewrites a device."""
    device_ids = linked_device_ids(hass, entry)
    async_apply_links(hass, entry, device_ids)

    @callback
    def _device_updated(event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        if event.data.get("action") != "update":
            return
        if "configuration_url" not in event.data.get("changes", {}):
            return
        async_apply_links(hass, entry, [event.data["device_id"]])

    return async_track_device_registry_updated_event(hass, device_ids, _device_updated)
