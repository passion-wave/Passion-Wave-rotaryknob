"""Secure first-use pairing for PassionWave ESPHome endpoints."""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import os
import re
from typing import Any

from aioesphomeapi import APIClient, APIConnectionError
from zeroconf import ServiceStateChange
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo

from homeassistant import config_entries
from homeassistant.components import zeroconf
from homeassistant.components.esphome.encryption_key_storage import (
    async_get_encryption_key_storage,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr

from .const import (
    BRIDGE_PROJECT_NAME,
    ESPHOME_API_PORT,
    S3_PROJECT_NAME,
)
from .identity import normalized_product_name

PASSIONWAVE_SERVICE_TYPE = "_passionwave._tcp.local."
# ESPHome reserves the all-zero PSK for the bounded first-use provisioning
# channel. The session still uses an ephemeral Noise handshake, but does not
# authenticate the peer until the generated device key has been installed.
KEY_SWITCH_ATTEMPTS = 10
ZERO_NOISE_PSK = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
SUPPORTED_PROJECTS = {S3_PROJECT_NAME, BRIDGE_PROJECT_NAME}
_SUPPRESSION_TASKS_KEY = "passion_wave_esphome_discovery_suppression"


@dataclass(frozen=True, slots=True)
class DiscoveredEndpoint:
    """One PassionWave processor announced over ESPHome mDNS."""

    host: str
    port: int
    project_name: str
    friendly_name: str
    mac_address: str
    pair_hash: str = ""
    product_name: str = ""


@dataclass(frozen=True, slots=True)
class DiscoveredRotaryKnob:
    """Two distinct roles with the same identity from the USB installer."""

    display: DiscoveredEndpoint
    bridge: DiscoveredEndpoint


class PairingError(Exception):
    """Base error for a secure endpoint pairing failure."""


class ProvisioningWindowClosed(PairingError):
    """The endpoint no longer accepts first-use provisioning."""


class UnexpectedEndpoint(PairingError):
    """The selected host is not the expected PassionWave processor."""


def _decode_property(value: bytes | str | None) -> str:
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return value or ""


def endpoint_from_discovery(
    host: str, port: int | None, properties: dict[bytes, bytes] | dict[str, str]
) -> DiscoveredEndpoint | None:
    """Read the identity announced by one of the prepared processors."""
    data = {_decode_property(key): _decode_property(value) for key, value in properties.items()}
    project = data.get("project_name", "")
    raw_mac = data.get("mac", "")
    if not host or project not in SUPPORTED_PROJECTS or not raw_mac:
        return None
    mac = dr.format_mac(raw_mac)
    if not re.fullmatch(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}", mac):
        return None
    pair_hash = data.get("pw_pair", "")
    product_name = data.get("pw_name", "")
    try:
        valid_name = (
            normalized_product_name(product_name) == product_name
            and len(product_name.encode()) <= 48
        )
    except ValueError:
        valid_name = False
    if not re.fullmatch(r"[0-9a-f]{64}", pair_hash) or not valid_name:
        pair_hash = ""
        product_name = ""
    return DiscoveredEndpoint(
        host=host.removesuffix("."),
        port=port or ESPHOME_API_PORT,
        project_name=project,
        friendly_name=data.get("friendly_name") or product_name or host,
        mac_address=mac,
        pair_hash=pair_hash,
        product_name=product_name,
    )


def discovered_rotaryknobs(
    endpoints: list[DiscoveredEndpoint],
) -> dict[str, DiscoveredRotaryKnob]:
    """Only offer complete, unambiguous groups from one flash session."""
    groups: dict[str, set[DiscoveredEndpoint]] = {}
    for endpoint in endpoints:
        if endpoint.pair_hash:
            groups.setdefault(endpoint.pair_hash, set()).add(endpoint)
    pairs = {}
    for pair_hash, members in groups.items():
        if len(members) != 2:
            continue
        by_role = {endpoint.project_name: endpoint for endpoint in members}
        if by_role.keys() != SUPPORTED_PROJECTS:
            continue
        display, bridge = by_role[S3_PROJECT_NAME], by_role[BRIDGE_PROJECT_NAME]
        if (
            display.product_name == bridge.product_name
            and display.host != bridge.host
            and display.mac_address != bridge.mac_address
        ):
            pairs[pair_hash] = DiscoveredRotaryKnob(display, bridge)
    return pairs


async def async_discover_endpoints(
    hass: HomeAssistant, timeout: float = 2.5
) -> list[DiscoveredEndpoint]:
    """Discover supported PassionWave endpoints on the local network."""
    zc = await zeroconf.async_get_instance(hass)
    endpoints: dict[tuple[str, str], DiscoveredEndpoint] = {}
    pending: set[asyncio.Task[None]] = set()

    async def resolve(service_type: str, name: str) -> None:
        info = AsyncServiceInfo(service_type, name)
        if not await info.async_request(zc, 3000):
            return
        if info.server and (
            endpoint := endpoint_from_discovery(info.server, info.port, info.properties)
        ):
            endpoints[(endpoint.project_name, endpoint.host)] = endpoint

    def on_service_state_change(
        zeroconf: Any,
        service_type: str,
        name: str,
        state_change: ServiceStateChange,
    ) -> None:
        del zeroconf
        if state_change is ServiceStateChange.Removed:
            return
        task = hass.async_create_task(resolve(service_type, name))
        pending.add(task)
        task.add_done_callback(pending.discard)

    browser = AsyncServiceBrowser(
        zc, PASSIONWAVE_SERVICE_TYPE, handlers=[on_service_state_change]
    )
    try:
        await asyncio.sleep(timeout)
        if pending:
            await asyncio.gather(*tuple(pending), return_exceptions=True)
    finally:
        await browser.async_cancel()
    return sorted(
        endpoints.values(), key=lambda item: (item.project_name, item.friendly_name)
    )


def existing_esphome_entry(
    hass: HomeAssistant, mac_address: str
) -> config_entries.ConfigEntry | None:
    normalized_mac = dr.format_mac(mac_address)
    return hass.config_entries.async_entry_for_domain_unique_id(
        "esphome", normalized_mac
    )


async def async_abort_pending_esphome_flow(
    hass: HomeAssistant, mac_address: str
) -> None:
    """Remove the technical ESPHome discovery tile for one owned endpoint."""
    normalized_mac = dr.format_mac(mac_address)
    for progress in hass.config_entries.flow.async_progress_by_handler(
        "esphome", include_uninitialized=True
    ):
        if progress.get("context", {}).get("unique_id") == normalized_mac:
            hass.config_entries.flow.async_abort(progress["flow_id"])


async def async_suppress_pending_esphome_discovery(
    hass: HomeAssistant, mac_address: str
) -> None:
    """Hide technical discovery until PassionWave owns the endpoint."""
    while existing_esphome_entry(hass, mac_address) is None:
        await async_abort_pending_esphome_flow(hass, mac_address)
        await asyncio.sleep(1)


def schedule_esphome_discovery_suppression(
    hass: HomeAssistant, mac_address: str
) -> None:
    """Watch for technical discovery without delaying the customer flow."""
    normalized_mac = dr.format_mac(mac_address)
    tasks: dict[str, asyncio.Task[None]] = hass.data.setdefault(
        _SUPPRESSION_TASKS_KEY, {}
    )
    if (existing := tasks.get(normalized_mac)) is not None and not existing.done():
        return

    task = hass.async_create_background_task(
        async_suppress_pending_esphome_discovery(hass, mac_address),
        f"Suppress ESPHome discovery for PassionWave {normalized_mac}",
    )
    tasks[normalized_mac] = task

    def remove_finished(finished: asyncio.Task[None]) -> None:
        if tasks.get(normalized_mac) is finished:
            tasks.pop(normalized_mac)

    task.add_done_callback(remove_finished)


async def _async_key_works(endpoint: DiscoveredEndpoint, noise_psk: str, zc: Any) -> bool:
    """Whether the processor accepts this key (an old entry may hold a dead one)."""
    if not noise_psk:
        return False
    client = APIClient(endpoint.host, endpoint.port, "", zeroconf_instance=zc, noise_psk=noise_psk)
    try:
        await client.connect(login=True)
    except APIConnectionError:
        return False
    finally:
        await client.disconnect()
    return True


async def async_accepts_zero_key(hass: HomeAssistant, endpoint: DiscoveredEndpoint) -> bool:
    """Whether the processor is open for first-use pairing (PW-HA-011).

    True after a fresh install and after a factory reset on the knob, which
    erases the key but keeps the setup identity, so the pair hash alone does
    not show that the processor has to be paired again.
    """
    zc = await zeroconf.async_get_instance(hass)
    return await _async_key_works(endpoint, ZERO_NOISE_PSK, zc)


async def async_secure_pair_endpoint(
    hass: HomeAssistant,
    endpoint: DiscoveredEndpoint,
    expected_project: str,
) -> config_entries.ConfigEntry:
    """Install a random key and create the matching ESPHome config entry.

    A processor that still accepts the zero key was installed afresh. An
    ESPHome entry left from an earlier installation holds a key the processor
    no longer knows; it gets the new key instead of being returned unusable
    (reinstall after a forgotten PIN, lab reflash).
    """
    stale = existing_esphome_entry(hass, endpoint.mac_address)
    zc = await zeroconf.async_get_instance(hass)
    client = APIClient(
        endpoint.host,
        endpoint.port,
        "",
        zeroconf_instance=zc,
        noise_psk=ZERO_NOISE_PSK,
    )
    try:
        await client.connect()
        info = await client.device_info()
        if info.project_name != expected_project:
            raise UnexpectedEndpoint(
                f"Expected {expected_project}, got {info.project_name or 'unknown'}"
            )
        if dr.format_mac(info.mac_address) != endpoint.mac_address:
            raise UnexpectedEndpoint("ESPHome reported a different processor MAC address")
        stale = existing_esphome_entry(hass, info.mac_address)

        encoded_key = base64.b64encode(os.urandom(32))
        key = encoded_key.decode()
        key_storage = await async_get_encryption_key_storage(hass)
        # Store first: if the device accepts the key but the response or the
        # following config flow is interrupted, ESPHome discovery can recover
        # the exact key instead of locking the customer out.
        await key_storage.async_store_key(info.mac_address, key)
        if not await client.noise_encryption_set_key(encoded_key):
            await key_storage.async_remove_key(info.mac_address)
            raise ProvisioningWindowClosed(endpoint.host)
        mac_address = info.mac_address
    except APIConnectionError as err:
        # Zero key refused: provisioned already, or the window timed out
        # (20 min after power-on). Keep the old entry only if its key works.
        if stale is not None and await _async_key_works(
            endpoint, stale.data.get("noise_psk", ""), zc
        ):
            return stale
        raise ProvisioningWindowClosed(endpoint.host) from err
    finally:
        await client.disconnect()

    # The processor switches to the new key a moment after confirming it. A
    # reconnect inside that gap hung until the entry was reloaded again.
    for _ in range(KEY_SWITCH_ATTEMPTS):
        if await _async_key_works(endpoint, key, zc):
            break
        await asyncio.sleep(1)

    if stale is not None:
        hass.config_entries.async_update_entry(stale, data={**stale.data, "noise_psk": key})
        await hass.config_entries.async_reload(stale.entry_id)
        return stale

    # A discovery flow may already be showing Home Assistant's manual key
    # prompt. Replace only the flow for this exact MAC, then drive the official
    # ESPHome config flow with the newly installed key.
    await async_abort_pending_esphome_flow(hass, mac_address)
    result = await hass.config_entries.flow.async_init(
        "esphome",
        context={"source": config_entries.SOURCE_USER},
        data={CONF_HOST: endpoint.host, CONF_PORT: endpoint.port},
    )
    if result["type"] is FlowResultType.FORM:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"noise_psk": key}
        )
    if result["type"] is not FlowResultType.CREATE_ENTRY:
        raise PairingError(
            f"ESPHome setup ended with {result['type']} at {result.get('step_id')}"
        )
    entry = result["result"]
    if not isinstance(entry, config_entries.ConfigEntry):
        raise PairingError("ESPHome did not return a config entry")
    return entry
