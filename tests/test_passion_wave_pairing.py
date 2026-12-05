"""Pairing over an ESPHome entry left from an earlier installation."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aioesphomeapi import APIConnectionError
import pytest

from custom_components.passion_wave.const import BRIDGE_PROJECT_NAME
from custom_components.passion_wave.pairing import (
    DiscoveredEndpoint,
    ProvisioningWindowClosed,
    async_secure_pair_endpoint,
)

MAC = "48:3f:da:d2:a7:ac"
ENDPOINT = DiscoveredEndpoint(
    host="192.0.2.20", port=6053, project_name=BRIDGE_PROJECT_NAME, friendly_name="Lab",
    mac_address=MAC, pair_hash="0" * 64, product_name="Lab",
)


def _hass():
    stale = SimpleNamespace(entry_id="stale", data={"host": "192.0.2.20", "noise_psk": "old"})
    entries = SimpleNamespace(
        async_update_entry=MagicMock(), async_reload=AsyncMock(),
        flow=SimpleNamespace(async_init=AsyncMock(), async_configure=AsyncMock()),
    )
    return SimpleNamespace(config_entries=entries), stale


def _run(hass, stale, client):
    storage = SimpleNamespace(async_store_key=AsyncMock(), async_remove_key=AsyncMock())
    with (
        patch("custom_components.passion_wave.pairing.existing_esphome_entry", return_value=stale),
        patch("custom_components.passion_wave.pairing.zeroconf.async_get_instance", new=AsyncMock()),
        patch("custom_components.passion_wave.pairing.APIClient",
              side_effect=client if isinstance(client, list) else None,
              return_value=None if isinstance(client, list) else client),
        patch("custom_components.passion_wave.pairing.async_get_encryption_key_storage",
              new=AsyncMock(return_value=storage)),
    ):
        return asyncio.run(async_secure_pair_endpoint(hass, ENDPOINT, BRIDGE_PROJECT_NAME))


def test_reinstalled_processor_rekeys_the_stale_entry():
    hass, stale = _hass()
    client = SimpleNamespace(
        connect=AsyncMock(), disconnect=AsyncMock(),
        device_info=AsyncMock(return_value=SimpleNamespace(project_name=BRIDGE_PROJECT_NAME, mac_address=MAC)),
        noise_encryption_set_key=AsyncMock(return_value=True),
    )
    assert _run(hass, stale, client) is stale
    data = hass.config_entries.async_update_entry.call_args.kwargs["data"]
    assert data["host"] == "192.0.2.20" and data["noise_psk"] not in ("", "old")
    hass.config_entries.async_reload.assert_awaited_once_with("stale")
    client.connect.assert_awaited_with(login=True)  # new key confirmed before the reload
    hass.config_entries.flow.async_init.assert_not_called()


def _refusing_client():
    return SimpleNamespace(connect=AsyncMock(side_effect=APIConnectionError("key")), disconnect=AsyncMock())


def test_provisioned_processor_keeps_its_entry():
    hass, stale = _hass()
    working = SimpleNamespace(connect=AsyncMock(), disconnect=AsyncMock())
    assert _run(hass, stale, [_refusing_client(), working]) is stale
    working.connect.assert_awaited_once_with(login=True)
    hass.config_entries.async_update_entry.assert_not_called()
    hass.config_entries.flow.async_init.assert_not_called()


def test_closed_window_with_a_dead_key_is_reported():
    """Provisioning timed out before pairing: the old key does not help either."""
    hass, stale = _hass()
    with pytest.raises(ProvisioningWindowClosed):
        _run(hass, stale, [_refusing_client(), _refusing_client()])
    hass.config_entries.async_update_entry.assert_not_called()
