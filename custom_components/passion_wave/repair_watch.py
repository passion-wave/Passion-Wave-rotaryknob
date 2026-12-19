"""Offer the re-pair as soon as a processor rejects its key (PW-HA-012/013).

After a factory reset or a reinstall both processors forget their key. Home
Assistant's ESPHome integration then opens one request per processor and asks
for a key the owner never had. This watcher closes those requests and starts
the one re-pair of the PassionWave entry instead. It needs neither a restart
nor a new discovery.

The re-pair is a reauth flow on purpose: a discovery card has an "Ignore"
button, and ignoring it would replace the existing entry (Home Assistant
removes an entry when a flow with its unique ID finishes).
"""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .broker import bridge_config_entry_id
from .const import CONF_S3_CONFIG_ENTRY_ID, DOMAIN
from .entity import PassionWaveConfigEntry, entry_value


def processor_entry_ids(hass: HomeAssistant, entry: PassionWaveConfigEntry) -> set[str]:
    """ESPHome entries of the two processors of one RotaryKnob."""
    ids = {entry_value(entry, CONF_S3_CONFIG_ENTRY_ID)}
    try:
        ids.add(bridge_config_entry_id(hass, entry))
    except HomeAssistantError:
        pass
    return {value for value in ids if isinstance(value, str) and value}


def _key_requests(hass: HomeAssistant) -> dict[str, str]:
    """Open ESPHome key requests: ESPHome entry ID to flow ID."""
    return {
        context["entry_id"]: flow["flow_id"]
        for flow in hass.config_entries.flow.async_progress_by_handler("esphome")
        if (context := flow.get("context", {})).get("source") == SOURCE_REAUTH
        and context.get("entry_id")
    }


@callback
def async_abort_key_requests(hass: HomeAssistant, entry_ids: set[str]) -> bool:
    """Close ESPHome's key requests for these processors; True when one was open."""
    found = [flow_id for entry_id, flow_id in _key_requests(hass).items() if entry_id in entry_ids]
    for flow_id in found:
        hass.config_entries.flow.async_abort(flow_id)
    return bool(found)


@callback
def async_offer_repair(hass: HomeAssistant) -> None:
    """Replace the key requests of our processors by the re-pair of their entry."""
    if not _key_requests(hass):
        return
    for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False):
        if async_abort_key_requests(hass, processor_entry_ids(hass, entry)):
            entry.async_start_reauth(hass)  # does nothing while one is open


@callback
def async_watch(hass: HomeAssistant) -> CALLBACK_TYPE:
    """Follow ESPHome's requests, also the ones opened before PassionWave started."""

    @callback
    def flow_changed(change: str, _flow_id: str) -> None:
        if change == "added":
            # Not yet: Home Assistant creates the notice under "Repairs" right
            # after this call, and only closing the flow later removes it.
            hass.loop.call_soon(async_offer_repair, hass)

    unsubscribe = hass.config_entries.flow.async_subscribe_flow(flow_changed)
    async_offer_repair(hass)
    return unsubscribe
