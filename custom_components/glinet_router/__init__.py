"""GL.iNet Router integration setup."""

from __future__ import annotations

from functools import partial

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
    Platform,
)
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import GLiNetApiClient
from .const import (
    ATTR_MESSAGE,
    ATTR_MESSAGE_ID,
    ATTR_PHONE_NUMBER,
    CONF_USE_SSL,
    DOMAIN,
    MAX_SMS_MESSAGE_ID_LENGTH,
    MAX_SMS_MESSAGE_LENGTH,
    MAX_SMS_PART_LENGTH,
    SERVICE_DELETE_SMS,
    SERVICE_MARK_SMS_READ,
    SERVICE_SEND_SMS,
)
from .coordinator import GLiNetConfigEntry, GLiNetCoordinator, GLiNetRuntimeData
from .errors import router_action, validation_error
from .util import build_endpoint, split_sms

PLATFORMS: tuple[Platform, ...] = (
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.DEVICE_TRACKER,
    Platform.SELECT,
    Platform.SWITCH,
    Platform.BUTTON,
)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
ATTR_CONFIG_ENTRY_ID = "config_entry_id"

SEND_SMS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_PHONE_NUMBER): vol.All(cv.string, vol.Length(min=3, max=32)),
        vol.Required(ATTR_MESSAGE): vol.All(
            cv.string, vol.Length(min=1, max=MAX_SMS_MESSAGE_LENGTH)
        ),
    }
)


def _non_blank_string(value: str) -> str:
    """Reject destructive-action identifiers containing only whitespace."""
    if not value.strip():
        raise vol.Invalid("value must contain a non-whitespace character")
    return value


SMS_MESSAGE_ACTION_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_MESSAGE_ID): vol.All(
            cv.string,
            vol.Length(min=1, max=MAX_SMS_MESSAGE_ID_LENGTH),
            _non_blank_string,
        ),
    }
)
SMS_SERVICES = {
    SERVICE_SEND_SMS: ("send", SEND_SMS_SCHEMA),
    SERVICE_MARK_SMS_READ: ("mark_read", SMS_MESSAGE_ACTION_SCHEMA),
    SERVICE_DELETE_SMS: ("delete", SMS_MESSAGE_ACTION_SCHEMA),
}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration actions."""
    for service, (action, schema) in SMS_SERVICES.items():
        hass.services.async_register(
            DOMAIN,
            service,
            partial(_async_handle_sms_action, hass, action),
            schema=schema,  # type: ignore[arg-type]
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GLiNetConfigEntry) -> bool:
    """Set up a GL.iNet router from a config entry."""
    endpoint = build_endpoint(
        entry.data[CONF_HOST], use_ssl=entry.data.get(CONF_USE_SSL, False)
    )
    session = async_get_clientsession(
        hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False)
    )
    client = GLiNetApiClient(
        endpoint=endpoint,
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        session=session,
    )
    coordinator = GLiNetCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = GLiNetRuntimeData(client=client, coordinator=coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GLiNetConfigEntry) -> bool:
    """Unload a GL.iNet router."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: GLiNetConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow deleting a client device the router no longer reports as connected."""
    router_id = entry.unique_id or entry.entry_id
    if (DOMAIN, router_id) in device.identifiers:
        return False
    if entry.state is not ConfigEntryState.LOADED:
        return False
    connected = {
        dr.format_mac(client.mac)
        for client in entry.runtime_data.coordinator.data.clients.values()
        if client.connected
    }
    return not any(
        kind == dr.CONNECTION_NETWORK_MAC and value in connected
        for kind, value in device.connections
    )


def _get_service_entry(hass: HomeAssistant, call: ServiceCall) -> GLiNetConfigEntry:
    """Resolve exactly one loaded router for an integration action."""
    requested_entry = call.data.get(ATTR_CONFIG_ENTRY_ID)
    candidates: list[GLiNetConfigEntry] = [
        entry
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        if requested_entry is None or entry.entry_id == requested_entry
    ]
    if len(candidates) != 1:
        raise validation_error("select_one_router")
    return candidates[0]


async def _async_handle_sms_action(
    hass: HomeAssistant, action: str, call: ServiceCall
) -> None:
    """Route an SMS action without logging identifiers or contents."""
    entry = _get_service_entry(hass, call)
    coordinator = entry.runtime_data.coordinator
    client = entry.runtime_data.client
    if action in ("mark_read", "delete"):
        if "sms_inbox" not in coordinator.data.capabilities:
            raise validation_error("no_sms_inbox")
        with router_action(hass, entry):
            if action == "mark_read":
                await client.async_mark_sms_read(message_id=call.data[ATTR_MESSAGE_ID])
            else:
                await client.async_delete_sms(message_id=call.data[ATTR_MESSAGE_ID])
        await coordinator.async_request_refresh()
        return
    bus = coordinator.data.values.get("modem_bus")
    if not isinstance(bus, str):
        raise validation_error("no_sms_modem")
    with router_action(hass, entry):
        for part in split_sms(call.data[ATTR_MESSAGE], MAX_SMS_PART_LENGTH):
            await client.async_send_sms(
                bus=bus, phone_number=call.data[ATTR_PHONE_NUMBER], message=part
            )
