"""Config flow for PassionWave."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    entity_registry as er,
    selector,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .const import (
    BRIDGE_PROJECT_NAME,
    BRIDGE_REGISTRATION_ORIGINAL_NAME,
    CONF_BRIDGE_REGISTRATION_ENTITY,
    CONF_BRIDGE_REGISTRATION_UNIQUE_ID,
    CONF_MA_CONFIG_ENTRY_ID,
    CONF_MEDIA_PLAYER,
    CONF_ONBOARDING_PAIR,
    CONF_ORBIT_PROFILE,
    CONF_PRODUCT_NAME,
    CONF_S3_CONFIG_ENTRY_ID,
    DOMAIN,
    LIGHT_ENTITY_ORIGINAL_NAMES,
    LIGHT_SLOT_KEYS,
    LIBRARY_EXCLUSION_KEYS,
    LIBRARY_FILTER_KEYS,
    LIBRARY_MODE_KEYS,
    LIBRARY_SELECTION_LIMIT,
    MEDIA_ALLOW_ALL_EXCEPT,
    MEDIA_ALLOW_SELECTED,
    MEDIA_ENTITY_ORIGINAL_NAME,
    ORBIT_PROFILE_ORIGINAL_NAME,
    S3_PROJECT_NAME,
    canonical_original_name,
    original_name_matches,
)
from .catalog_sync import s3_action
from .entity import entity_by_original_name
from .identity import (
    logical_product_title,
    normalized_product_name,
    processor_titles,
    s3_product_unique_id,
)
from .media import configured_media_uris, normalize_library_page
from .pairing import (
    DiscoveredRotaryKnob,
    PairingError,
    ProvisioningWindowClosed,
    async_accepts_zero_key,
    async_discover_endpoints,
    async_secure_pair_endpoint,
    discovered_rotaryknobs,
    endpoint_from_discovery,
    existing_esphome_entry,
    schedule_esphome_discovery_suppression,
)
from .repair_watch import async_abort_key_requests, processor_entry_ids


def _connection_schema(
    hass: HomeAssistant,
    defaults: dict[str, Any] | None = None,
    *,
    owner_entry_id: str | None = None,
    allow_processor_selection: bool = True,
) -> vol.Schema:
    values = defaults or {}

    def required(key: str, options: list[selector.SelectOptionDict]) -> vol.Marker:
        return (
            vol.Required(key, default=values[key])
            if key in values
            else vol.Required(key, default=options[0]["value"])
            if len(options) == 1
            else vol.Required(key)
        )

    registry = er.async_get(hass)

    def entity_label(entry: er.RegistryEntry) -> str:
        state = hass.states.get(entry.entity_id)
        if state and (friendly_name := state.attributes.get("friendly_name")):
            return str(friendly_name)
        return entry.name or entry.original_name or entry.entity_id

    ma_entry_options: list[selector.SelectOptionDict] = [
        {"value": entry.entry_id, "label": entry.title}
        for entry in hass.config_entries.async_entries("music_assistant")
    ]
    # Music Assistant keeps stale players (an old AirPlay or removed speaker)
    # in the registry. Offer only reachable players; a configured player that
    # is offline right now stays selectable and is marked, so editing the
    # options never silently drops it.
    def reachable(entity_id: str) -> bool:
        state = hass.states.get(entity_id)
        return state is not None and state.state not in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        )

    configured_player = values.get(CONF_MEDIA_PLAYER)
    media_player_options: list[selector.SelectOptionDict] = []
    for entry in registry.entities.values():
        if entry.platform != "music_assistant" or entry.domain != "media_player":
            continue
        if entry.disabled_by is not None and entry.entity_id != configured_player:
            continue
        if reachable(entry.entity_id):
            media_player_options.append(
                {"value": entry.entity_id, "label": entity_label(entry)}
            )
        elif entry.entity_id == configured_player:
            media_player_options.append(
                {
                    "value": entry.entity_id,
                    "label": f"{entity_label(entry)} · nicht erreichbar / unavailable",
                }
            )
    media_fields = {
        required(
            CONF_MA_CONFIG_ENTRY_ID, ma_entry_options
        ): selector.SelectSelector(selector.SelectSelectorConfig(options=ma_entry_options)),
        required(CONF_MEDIA_PLAYER, media_player_options): selector.SelectSelector(
            selector.SelectSelectorConfig(options=media_player_options)
        ),
    }
    if not allow_processor_selection:
        return vol.Schema(media_fields)

    def entry_host(entry: config_entries.ConfigEntry | None) -> str:
        if entry is None:
            return "host unbekannt / unknown"
        return str(
            getattr(entry, "data", {}).get("host") or "host unbekannt / unknown"
        )

    def identity_suffix(value: str | None) -> str:
        compact = "".join(
            character for character in str(value or "") if character.isalnum()
        )
        return compact[-6:].upper() if compact else "UNKNOWN"

    def endpoint_label(
        role: str,
        name: str,
        identity: str | None,
        host: str,
    ) -> str:
        return f"{role} — {name} — ID {identity_suffix(identity)} — {host}"

    registration_options: list[selector.SelectOptionDict] = [
        {
            "value": entry.entity_id,
            "label": endpoint_label(
                "BRIDGE / ESP32",
                entity_label(entry),
                getattr(
                    hass.config_entries.async_get_entry(entry.config_entry_id),
                    "unique_id",
                    None,
                )
                or getattr(entry, "unique_id", None),
                entry_host(
                    hass.config_entries.async_get_entry(entry.config_entry_id)
                ),
            ),
        }
        for entry in registry.entities.values()
        if entry.platform == "esphome"
        and entry.original_name == BRIDGE_REGISTRATION_ORIGINAL_NAME
        and _assignment_owner(
            hass,
            CONF_BRIDGE_REGISTRATION_ENTITY,
            entry.entity_id,
            owner_entry_id=owner_entry_id,
        )
        is None
    ]
    s3_entry_ids = {
        entry.config_entry_id
        for entry in registry.entities.values()
        if entry.platform == "esphome"
        and original_name_matches(
            entry.original_name, MEDIA_ENTITY_ORIGINAL_NAME
        )
        and entry.config_entry_id
    }
    s3_entry_options: list[selector.SelectOptionDict] = [
        {
            "value": entry.entry_id,
            "label": endpoint_label(
                "DISPLAY / S3",
                entry.title,
                getattr(entry, "unique_id", None),
                entry_host(entry),
            ),
        }
        for entry in hass.config_entries.async_entries("esphome")
        if entry.entry_id in s3_entry_ids
        and _assignment_owner(
            hass,
            CONF_S3_CONFIG_ENTRY_ID,
            entry.entry_id,
            owner_entry_id=owner_entry_id,
        )
        is None
    ]
    return vol.Schema(
        {
            vol.Required(
                CONF_PRODUCT_NAME,
                default=values.get(CONF_PRODUCT_NAME, "RotaryKnob"),
            ): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
            ),
            required(
                CONF_S3_CONFIG_ENTRY_ID, s3_entry_options
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(options=s3_entry_options)
            ),
            required(
                CONF_BRIDGE_REGISTRATION_ENTITY, registration_options
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(options=registration_options)
            ),
            **media_fields,
        }
    )


def _lights_schema(
    hass: HomeAssistant, defaults: dict[str, Any] | None = None
) -> vol.Schema:
    """Build four stable, user-readable light-slot selectors."""
    values = defaults or {}
    registry = er.async_get(hass)
    options: list[selector.SelectOptionDict] = [
        {"value": "", "label": "Nicht belegt / Not assigned"}
    ]
    for entry in registry.entities.values():
        if entry.domain != "light" or entry.disabled_by is not None:
            continue
        state = hass.states.get(entry.entity_id)
        friendly_name = state.attributes.get("friendly_name") if state else None
        options.append(
            {
                "value": entry.entity_id,
                "label": str(
                    friendly_name
                    or entry.name
                    or entry.original_name
                    or entry.entity_id
                ),
            }
        )
    options[1:] = sorted(options[1:], key=lambda item: item["label"].casefold())
    known_values = {option["value"] for option in options}
    for key in LIGHT_SLOT_KEYS:
        configured = values.get(key, "")
        if configured and configured not in known_values:
            options.append(
                {
                    "value": configured,
                    "label": f"Nicht mehr verfügbar · {configured}",
                }
            )
            known_values.add(configured)

    return vol.Schema(
        {
            vol.Optional(key, default=values.get(key, "")): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options)
            )
            for key in LIGHT_SLOT_KEYS
        }
    )


async def _async_load_catalogs(
    flow: config_entries.ConfigFlow | config_entries.OptionsFlow,
    config_entry_id: str,
) -> dict[str, list[dict[str, str]]]:
    """Load selectable Music Assistant catalogs concurrently."""

    async def load(media_type: str) -> tuple[str, list[dict[str, str]]]:
        response = await flow.hass.services.async_call(
            "music_assistant",
            "get_library",
            {
                "config_entry_id": config_entry_id,
                "media_type": media_type,
                "offset": 0,
                "limit": LIBRARY_SELECTION_LIMIT,
            },
            blocking=True,
            return_response=True,
        )
        page = normalize_library_page(response, media_type, 0, LIBRARY_SELECTION_LIMIT)
        return media_type, page["items"]

    return dict(
        await asyncio.gather(*(load(media_type) for media_type in LIBRARY_FILTER_KEYS))
    )


def _library_schema(
    catalogs: dict[str, list[dict[str, str]]],
    defaults: dict[str, Any] | None = None,
) -> vol.Schema:
    values = defaults or {}
    fields = {}
    modes = [
        {"value": MEDIA_ALLOW_SELECTED, "label": "Nichts erlauben außer den Freigaben / Allow only approvals"},
        {"value": MEDIA_ALLOW_ALL_EXCEPT, "label": "Alles erlauben außer den Ausnahmen / Allow all except exclusions"},
    ]
    for media_type in LIBRARY_FILTER_KEYS:
        mode_key = LIBRARY_MODE_KEYS[media_type]
        mode = values.get(mode_key)
        if mode not in (MEDIA_ALLOW_SELECTED, MEDIA_ALLOW_ALL_EXCEPT):
            mode = MEDIA_ALLOW_SELECTED
        fields[vol.Optional(mode_key, default=mode)] = selector.SelectSelector(
            selector.SelectSelectorConfig(options=modes, mode=selector.SelectSelectorMode.DROPDOWN)
        )
        options: list[selector.SelectOptionDict] = []
        known: set[str] = set()
        for item in catalogs.get(media_type, []):
            uri = item["uri"]
            if not uri or uri in known:
                continue
            known.add(uri)
            options.append({"value": uri, "label": item["name"]})
        for key in (LIBRARY_FILTER_KEYS[media_type], LIBRARY_EXCLUSION_KEYS[media_type]):
            selected = configured_media_uris(values.get(key))
            unavailable = [
                {"value": uri, "label": f"Nicht mehr verfügbar · {uri}"}
                for uri in selected if uri not in known
            ]
            fields[vol.Optional(key, default=selected)] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[*options, *unavailable],
                    multiple=True,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    sort=False,
                )
            )
    return vol.Schema(fields)


def _normalize_visibility(user_input: dict[str, Any]) -> dict[str, Any]:
    """Keep both lists when the owner switches a category's approval mode."""
    for key in (*LIBRARY_FILTER_KEYS.values(), *LIBRARY_EXCLUSION_KEYS.values()):
        user_input[key] = configured_media_uris(user_input.get(key))
    return user_input


def _registration_entry(
    registry: er.EntityRegistry, entity_id: str
) -> er.RegistryEntry | None:
    """Validate the firmware-side registration contract."""
    entry = registry.async_get(entity_id)
    if (
        entry is None
        or entry.platform != "esphome"
        or entry.original_name != BRIDGE_REGISTRATION_ORIGINAL_NAME
    ):
        return None
    return entry


def _assignment_owner(
    hass: HomeAssistant,
    key: str,
    value: str,
    *,
    owner_entry_id: str | None,
) -> str | None:
    """Return a different PassionWave entry already owning one processor."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.entry_id == owner_entry_id:
            continue
        configured = entry.options.get(key, entry.data.get(key))
        if configured == value:
            return entry.entry_id

    if key != CONF_BRIDGE_REGISTRATION_ENTITY:
        return None
    state = hass.states.get(value)
    registered_owner = str(state.state).strip() if state is not None else ""
    if not registered_owner or registered_owner in {"unknown", "unavailable"}:
        return None
    entry = hass.config_entries.async_get_entry(registered_owner)
    if (
        entry is not None
        and entry.domain == DOMAIN
        and entry.entry_id != owner_entry_id
    ):
        return entry.entry_id
    return None


def _assignment_error(
    hass: HomeAssistant,
    data: dict[str, Any],
    *,
    owner_entry_id: str | None,
) -> str | None:
    """Reject cross-product assignments before any registration is written."""
    if _assignment_owner(
        hass,
        CONF_S3_CONFIG_ENTRY_ID,
        data[CONF_S3_CONFIG_ENTRY_ID],
        owner_entry_id=owner_entry_id,
    ):
        return "s3_already_owned"
    if _assignment_owner(
        hass,
        CONF_BRIDGE_REGISTRATION_ENTITY,
        data[CONF_BRIDGE_REGISTRATION_ENTITY],
        owner_entry_id=owner_entry_id,
    ):
        return "bridge_already_owned"
    return None


def _confirmation_labels(
    hass: HomeAssistant,
    data: dict[str, Any],
    *,
    owner_entry_id: str | None,
) -> dict[str, str]:
    """Build explicit processor identities for the final confirmation screen."""
    schema = _connection_schema(hass, data, owner_entry_id=owner_entry_id)
    labels: dict[str, str] = {}
    display_title, bridge_title = processor_titles(data[CONF_PRODUCT_NAME])
    for marker, field in schema.schema.items():
        key = marker.schema
        if key not in {CONF_S3_CONFIG_ENTRY_ID, CONF_BRIDGE_REGISTRATION_ENTITY}:
            continue
        selected = data[key]
        option = next(
            (
                item
                for item in field.config["options"]
                if item["value"] == selected
            ),
            None,
        )
        is_display = key == CONF_S3_CONFIG_ENTRY_ID
        assigned_title = display_title if is_display else bridge_title
        endpoint = option["label"] if option else selected
        labels["display" if is_display else "bridge"] = (
            f"{assigned_title} ← {endpoint}"
        )
    return labels


def _s3_config_entry_is_valid(hass: HomeAssistant, entry_id: str) -> bool:
    """Validate that the selected ESPHome entry owns the display contract."""
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != "esphome":
        return False
    return any(
        entity.platform == "esphome"
        and entity.config_entry_id == entry_id
        and original_name_matches(
            entity.original_name, MEDIA_ENTITY_ORIGINAL_NAME
        )
        for entity in er.async_get(hass).entities.values()
    )


def _abort_matching_discovery_flows(
    hass: HomeAssistant, current_flow_id: str, unique_id: str
) -> None:
    """Let an explicit user flow replace the matching discovery dialog."""
    flow_manager = hass.config_entries.flow
    for progress in flow_manager.async_progress_by_handler(
        DOMAIN, include_uninitialized=True
    ):
        context = progress.get("context", {})
        if (
            progress["flow_id"] != current_flow_id
            and context.get("source") != config_entries.SOURCE_USER
            and context.get("unique_id") == unique_id
        ):
            flow_manager.async_abort(progress["flow_id"])


def _current_s3_light_defaults(hass: HomeAssistant, entry_id: str) -> dict[str, str]:
    """Adopt existing firmware targets during blueprint-to-flow migration."""
    defaults = dict.fromkeys(LIGHT_SLOT_KEYS, "")
    names_to_keys = dict(zip(LIGHT_ENTITY_ORIGINAL_NAMES, LIGHT_SLOT_KEYS, strict=True))
    for entity in er.async_get(hass).entities.values():
        key = names_to_keys.get(canonical_original_name(entity.original_name))
        if (
            key is None
            or entity.platform != "esphome"
            or entity.config_entry_id != entry_id
        ):
            continue
        state = hass.states.get(entity.entity_id)
        if state is not None and state.state.startswith("light."):
            defaults[key] = state.state
    return defaults


class PassionWaveConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the PassionWave config flow."""

    VERSION = 4

    def __init__(self) -> None:
        """Initialize the two-step flow."""
        self._pending_data: dict[str, Any] = {}
        self._entry_title = "PassionWave RotaryKnob"
        self._catalogs: dict[str, list[dict[str, str]]] = {}
        self._library_error = False
        self._suggested_pair_hash: str | None = None
        self._paired: tuple[DiscoveredRotaryKnob, str, str] | None = None
        self._processor_data: dict[str, Any] | None = None

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Use the identified display to suggest one complete RotaryKnob."""
        endpoint = endpoint_from_discovery(
            discovery_info.hostname,
            discovery_info.port,
            discovery_info.properties,
        )
        if endpoint is None or not endpoint.pair_hash:
            return self.async_abort(reason="setup_identity_missing")

        schedule_esphome_discovery_suppression(self.hass, endpoint.mac_address)
        if endpoint.project_name == BRIDGE_PROJECT_NAME:
            return self.async_abort(reason="bridge_transport")

        self._suggested_pair_hash = endpoint.pair_hash
        await self.async_set_unique_id(f"rotaryknob_{endpoint.mac_address}")
        existing = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, self.unique_id
        )
        if existing is not None and (
            {**existing.data, **existing.options}.get(CONF_ONBOARDING_PAIR)
            != endpoint.pair_hash
            or await async_accepts_zero_key(self.hass, endpoint)
        ):
            # Reinstalled through the website (new setup identity) or reset to
            # factory settings on the knob (same identity, key erased, PW-HA-011):
            # both processors no longer know the stored keys. Pair them
            # again into the existing entry instead of making the owner delete
            # and re-add the product (all media and light settings stay).
            # The entry's own reauth flow does it: "Ignore" on a discovery card
            # would replace the entry and lose its settings.
            existing.async_start_reauth(self.hass)
            return self.async_abort(reason="repair_started")
        self._abort_if_unique_id_configured()
        return await self.async_step_pair()

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """A processor rejects its key or was set up anew: offer the re-pair."""
        del entry_data
        return await self.async_step_repair()

    async def async_step_repair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Re-pair a reset or reinstalled RotaryKnob into its existing entry."""
        entry = self._get_reauth_entry()
        # ESPHome asks for a key the owner never had, also while this is open.
        async_abort_key_requests(self.hass, processor_entry_ids(self.hass, entry))
        errors: dict[str, str] = {}
        if user_input is not None:
            endpoints = await async_discover_endpoints(self.hass)
            # By the display's MAC: a reinstall changes the setup identity.
            pair = next(
                (
                    pair
                    for pair in discovered_rotaryknobs(endpoints).values()
                    if f"rotaryknob_{pair.display.mac_address}" == entry.unique_id
                ),
                None,
            )
            if pair is None:
                errors["base"] = "pair_incomplete"
            else:
                try:
                    display_entry = await async_secure_pair_endpoint(
                        self.hass, pair.display, S3_PROJECT_NAME
                    )
                    bridge_entry = await async_secure_pair_endpoint(
                        self.hass, pair.bridge, BRIDGE_PROJECT_NAME
                    )
                except ProvisioningWindowClosed:
                    errors["base"] = "provisioning_window_closed"
                except PairingError:
                    errors["base"] = "pairing_failed"
                else:
                    registration = None
                    for _ in range(20):
                        registration = self._bridge_registration(bridge_entry.entry_id)
                        if registration and _s3_config_entry_is_valid(
                            self.hass, display_entry.entry_id
                        ):
                            break
                        await asyncio.sleep(0.5)
                    else:
                        registration = None
                    if registration is None:
                        errors["base"] = "pair_incomplete"
                    else:
                        updates = {
                            CONF_ONBOARDING_PAIR: pair.display.pair_hash,
                            CONF_S3_CONFIG_ENTRY_ID: display_entry.entry_id,
                            CONF_BRIDGE_REGISTRATION_ENTITY: registration.entity_id,
                            CONF_BRIDGE_REGISTRATION_UNIQUE_ID: registration.unique_id,
                        }
                        changes: dict[str, Any] = {"data": {**entry.data, **updates}}
                        if entry.options:
                            changes["options"] = {**entry.options, **updates}
                        async_abort_key_requests(
                            self.hass, {display_entry.entry_id, bridge_entry.entry_id}
                        )
                        return self.async_update_reload_and_abort(
                            entry, reason="repair_successful", **changes
                        )
        return self.async_show_form(
            step_id="repair",
            data_schema=vol.Schema({}),
            description_placeholders={"name": entry.title},
            errors=errors,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start the one-device setup."""
        return await self.async_step_pair()

    def _bridge_registration(self, bridge_entry_id: str) -> er.RegistryEntry | None:
        return next(
            (
                entry
                for entry in er.async_get(self.hass).entities.values()
                if entry.platform == "esphome"
                and entry.config_entry_id == bridge_entry_id
                and entry.original_name == BRIDGE_REGISTRATION_ORIGINAL_NAME
            ),
            None,
        )

    def _pair_already_owned(self, pair: DiscoveredRotaryKnob) -> bool:
        display = existing_esphome_entry(self.hass, pair.display.mac_address)
        if display and _assignment_owner(
            self.hass, CONF_S3_CONFIG_ENTRY_ID, display.entry_id, owner_entry_id=None
        ):
            return True

        bridge = existing_esphome_entry(self.hass, pair.bridge.mac_address)
        return bool(
            bridge
            and (registration := self._bridge_registration(bridge.entry_id))
            and _assignment_owner(
                self.hass,
                CONF_BRIDGE_REGISTRATION_ENTITY,
                registration.entity_id,
                owner_entry_id=None,
            )
        )

    async def async_step_pair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer one choice per verified installer identity."""
        endpoints = await async_discover_endpoints(self.hass)
        for endpoint in endpoints:
            if endpoint.pair_hash:
                schedule_esphome_discovery_suppression(self.hass, endpoint.mac_address)
        pairs = {
            pair_hash: pair
            for pair_hash, pair in discovered_rotaryknobs(endpoints).items()
            if not self._pair_already_owned(pair)
        }
        errors: dict[str, str] = {}

        if user_input and (selected := user_input.get(CONF_ONBOARDING_PAIR)):
            if (pair := pairs.get(selected)) is None:
                errors["base"] = "endpoint_unavailable"
            else:
                await self.async_set_unique_id(f"rotaryknob_{pair.display.mac_address}")
                self._abort_if_unique_id_configured()
                try:
                    display_entry = await async_secure_pair_endpoint(
                        self.hass, pair.display, S3_PROJECT_NAME
                    )
                    bridge_entry = await async_secure_pair_endpoint(
                        self.hass, pair.bridge, BRIDGE_PROJECT_NAME
                    )
                except ProvisioningWindowClosed:
                    errors["base"] = "provisioning_window_closed"
                except PairingError:
                    errors["base"] = "pairing_failed"
                else:
                    self._paired = (pair, display_entry.entry_id, bridge_entry.entry_id)
                    return await self.async_step_pair_wait()

        schema = vol.Schema({})
        if pairs:
            choices = [
                {
                    "value": pair_hash,
                    "label": f"{pair.display.product_name} · {pair_hash[:8].upper()}",
                }
                for pair_hash, pair in sorted(
                    pairs.items(),
                    key=lambda item: (item[1].display.product_name.casefold(), item[0]),
                )
            ]
            if self._suggested_pair_hash in pairs:
                choice = vol.Required(CONF_ONBOARDING_PAIR, default=self._suggested_pair_hash)
            elif len(choices) == 1:
                choice = vol.Required(CONF_ONBOARDING_PAIR, default=choices[0]["value"])
            else:
                choice = vol.Required(CONF_ONBOARDING_PAIR)
            schema = vol.Schema(
                {choice: selector.SelectSelector(selector.SelectSelectorConfig(options=choices))}
            )
        elif not errors:
            errors["base"] = "pair_incomplete"

        return self.async_show_form(step_id="pair", data_schema=schema, errors=errors)

    async def async_step_pair_wait(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Resume the selected pair as soon as both ESPHome entries are ready."""
        if self._paired is None:
            return await self.async_step_pair()

        pair, display_entry_id, bridge_entry_id = self._paired
        for _ in range(20):
            registration = self._bridge_registration(bridge_entry_id)
            if registration and _s3_config_entry_is_valid(self.hass, display_entry_id):
                self._processor_data = {
                    CONF_PRODUCT_NAME: pair.display.product_name,
                    CONF_ONBOARDING_PAIR: pair.display.pair_hash,
                    CONF_S3_CONFIG_ENTRY_ID: display_entry_id,
                    CONF_BRIDGE_REGISTRATION_ENTITY: registration.entity_id,
                }
                return await self.async_step_connection()
            await asyncio.sleep(0.5)

        return self.async_show_form(step_id="pair_wait", data_schema=vol.Schema({}))

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure the media source for the already selected RotaryKnob."""
        if self._processor_data is None:
            return await self.async_step_pair()

        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**user_input, **self._processor_data}
            registration = _registration_entry(
                er.async_get(self.hass), data[CONF_BRIDGE_REGISTRATION_ENTITY]
            )
            if not _s3_config_entry_is_valid(self.hass, data[CONF_S3_CONFIG_ENTRY_ID]):
                errors["base"] = "invalid_s3_device"
            elif registration is None:
                errors["base"] = "invalid_bridge_registration_entity"
            elif assignment_error := _assignment_error(self.hass, data, owner_entry_id=None):
                errors["base"] = assignment_error
            elif (product_unique_id := s3_product_unique_id(
                self.hass, data[CONF_S3_CONFIG_ENTRY_ID]
            )) is None:
                errors["base"] = "invalid_s3_device"
            else:
                _abort_matching_discovery_flows(self.hass, self.flow_id, product_unique_id)
                await self.async_set_unique_id(product_unique_id)
                self._abort_if_unique_id_configured()
                data[CONF_BRIDGE_REGISTRATION_UNIQUE_ID] = registration.unique_id
                self._entry_title = logical_product_title(data[CONF_PRODUCT_NAME])
                self._pending_data = data
                return await self.async_step_confirm()

        return self.async_show_form(
            step_id="connection",
            data_schema=_connection_schema(
                self.hass, user_input, allow_processor_selection=False
            ),
            errors=errors,
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Require an explicit final check of both physical processors."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if assignment_error := _assignment_error(
                self.hass, self._pending_data, owner_entry_id=None
            ):
                errors["base"] = assignment_error
            else:
                return await self.async_step_lights()
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders=_confirmation_labels(
                self.hass, self._pending_data, owner_entry_id=None
            ),
        )

    async def async_step_lights(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Assign the four customer-facing light positions."""
        if user_input is not None:
            self._pending_data.update(user_input)
            try:
                self._catalogs = await _async_load_catalogs(
                    self, self._pending_data[CONF_MA_CONFIG_ENTRY_ID]
                )
            except HomeAssistantError:
                self._library_error = True
            return await self.async_step_library()
        return self.async_show_form(
            step_id="lights",
            data_schema=_lights_schema(
                self.hass,
                _current_s3_light_defaults(
                    self.hass,
                    self._pending_data[CONF_S3_CONFIG_ENTRY_ID],
                ),
            ),
        )

    async def async_step_library(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select the visible Music Assistant entries."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._entry_title,
                data={
                    **self._pending_data,
                    **_normalize_visibility(user_input),
                },
            )
        return self.async_show_form(
            step_id="library",
            data_schema=_library_schema(self._catalogs),
            errors={"base": "library_unavailable"} if self._library_error else {},
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return the options flow."""
        return PassionWaveOptionsFlow(config_entry)


PARENT_PIN_ACTION = "pw_set_parent_pin"


class PassionWaveOptionsFlow(config_entries.OptionsFlow):
    """Update PassionWave targets without YAML or a blueprint."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry
        self._pending_data: dict[str, Any] = {}
        self._catalogs: dict[str, list[dict[str, str]]] = {}
        self._library_error = False
        self._orbit_profile: str | None = None

    def _orbit_profile_entity(self, s3_id: str | None) -> str | None:
        if not s3_id:
            return None
        return entity_by_original_name(self.hass, s3_id, ORBIT_PROFILE_ORIGINAL_NAME)


    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose between the knob assignment and a new parent PIN."""
        return self.async_show_menu(
            step_id="init", menu_options=["connection", "parent_pin"]
        )

    async def async_step_parent_pin(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set a new parent PIN on the knob (forgotten PIN, Music Assistant mode).

        Only the paired Home Assistant can do this: the knob refuses the action
        on a connection without its installed key.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            pin = str(user_input.get("pin", ""))
            if not (4 <= len(pin) <= 8 and pin.isascii() and pin.isdigit()):
                errors["pin"] = "pin_format"
            elif pin != str(user_input.get("pin_confirm", "")):
                errors["pin_confirm"] = "pin_mismatch"
            elif (service := s3_action(self.hass, self._entry, PARENT_PIN_ACTION)) is None:
                errors["base"] = "pin_unsupported"
            else:
                try:
                    await self.hass.services.async_call(
                        "esphome", service, {"pin": pin}, blocking=True
                    )
                except HomeAssistantError:
                    errors["base"] = "pin_unsupported"
                else:
                    return self.async_create_entry(data=dict(self._entry.options))
        password = selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        )
        return self.async_show_form(
            step_id="parent_pin",
            data_schema=vol.Schema(
                {vol.Required("pin"): password, vol.Required("pin_confirm"): password}
            ),
            errors=errors,
        )

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the typed target selectors."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                user_input[CONF_PRODUCT_NAME] = normalized_product_name(
                    user_input.get(CONF_PRODUCT_NAME, "RotaryKnob")
                )
            except ValueError:
                errors["base"] = "invalid_product_name"
            registration = _registration_entry(
                er.async_get(self.hass),
                user_input[CONF_BRIDGE_REGISTRATION_ENTITY],
            )
            if errors:
                pass
            elif not _s3_config_entry_is_valid(
                self.hass, user_input[CONF_S3_CONFIG_ENTRY_ID]
            ):
                errors["base"] = "invalid_s3_device"
            elif registration is None:
                errors["base"] = "invalid_bridge_registration_entity"
            elif assignment_error := _assignment_error(
                self.hass, user_input, owner_entry_id=self._entry.entry_id
            ):
                errors["base"] = assignment_error
            else:
                user_input[CONF_BRIDGE_REGISTRATION_UNIQUE_ID] = registration.unique_id
                self._pending_data = user_input
                return await self.async_step_confirm()
        defaults = {**self._entry.data, **self._entry.options}
        return self.async_show_form(
            step_id="connection",
            data_schema=_connection_schema(
                self.hass,
                user_input or defaults,
                owner_entry_id=self._entry.entry_id,
            ),
            errors=errors,
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm that the edited entry still owns both selected processors."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if assignment_error := _assignment_error(
                self.hass,
                self._pending_data,
                owner_entry_id=self._entry.entry_id,
            ):
                errors["base"] = assignment_error
            else:
                return await self.async_step_lights()
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders=_confirmation_labels(
                self.hass,
                self._pending_data,
                owner_entry_id=self._entry.entry_id,
            ),
        )

    async def async_step_lights(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update the four light positions before media approvals."""
        defaults = {**self._entry.data, **self._entry.options}
        s3_id = self._pending_data.get(CONF_S3_CONFIG_ENTRY_ID)
        entity_id = self._orbit_profile_entity(s3_id)
        state = self.hass.states.get(entity_id) if entity_id else None
        schema = _lights_schema(self.hass, defaults)
        orbit_options = state.attributes.get("options", ()) if state else ()
        if state is not None and state.state in orbit_options:
            schema = schema.extend(
                {
                    vol.Optional(CONF_ORBIT_PROFILE, default=state.state):
                        selector.SelectSelector(selector.SelectSelectorConfig(
                            options=list(orbit_options),
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )),
                }
            )
        if user_input is not None:
            self._orbit_profile = user_input.pop(CONF_ORBIT_PROFILE, None)
            self._pending_data.update(user_input)
            try:
                self._catalogs = await _async_load_catalogs(
                    self, self._pending_data[CONF_MA_CONFIG_ENTRY_ID]
                )
            except HomeAssistantError:
                self._library_error = True
            return await self.async_step_library()
        return self.async_show_form(
            step_id="lights",
            data_schema=schema,
        )

    async def async_step_library(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update the visible Music Assistant entries."""
        defaults = {**self._entry.data, **self._entry.options}
        if self._pending_data.get(CONF_MA_CONFIG_ENTRY_ID) != defaults.get(CONF_MA_CONFIG_ENTRY_ID):
            defaults = {}
        if user_input is not None and self._orbit_profile is not None:
            entity_id = self._orbit_profile_entity(
                self._pending_data.get(CONF_S3_CONFIG_ENTRY_ID)
            )
            state = self.hass.states.get(entity_id) if entity_id else None
            try:
                if (
                    state is None
                    or state.state in ("unknown", "unavailable")
                    or self._orbit_profile not in state.attributes.get("options", ())
                ):
                    raise HomeAssistantError("The Orbit profile selector is unavailable")
                if state.state != self._orbit_profile:
                    await self.hass.services.async_call(
                        "select",
                        "select_option",
                        {"entity_id": entity_id, "option": self._orbit_profile},
                        blocking=True,
                    )
            except HomeAssistantError:
                return self.async_show_form(
                    step_id="library",
                    data_schema=_library_schema(self._catalogs, {**defaults, **user_input}),
                    errors={"base": "orbit_profile_unavailable"},
                )
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    **self._pending_data,
                    **_normalize_visibility(user_input),
                },
            )
        return self.async_show_form(
            step_id="library",
            data_schema=_library_schema(self._catalogs, defaults),
            errors={"base": "library_unavailable"} if self._library_error else {},
        )
