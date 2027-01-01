"""Coordinator failures, control routing and translated errors."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from aiohttp import ClientError
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import async_get_platforms

from custom_components.glinet_router.api import (
    GLiNetApiClient,
    GLiNetAuthenticationError,
    GLiNetError,
)
from custom_components.glinet_router.const import DOMAIN
from custom_components.glinet_router.models import RouterSnapshot

from .common import ROUTER_ID, mock_entry

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

WRITES = (
    "async_set_internet_priority",
    "async_set_tailscale",
    "async_set_adguard",
    "async_set_led",
    "async_set_wifi_enabled",
    "async_set_wifi_tx_power",
    "async_reboot_router",
    "async_reconnect_cellular",
    "async_mark_all_sms_read",
    "async_delete_all_read_sms",
    "async_delete_all_sent_sms",
    "async_mark_sms_read",
    "async_delete_sms",
    "async_send_sms",
)


def snapshot(**values) -> RouterSnapshot:
    return RouterSnapshot(
        values={"modem_bus": "test-bus", **values},
        capabilities={"router", "sms_inbox"},
    )


@pytest.fixture
def client(monkeypatch) -> dict[str, AsyncMock]:
    mocks = {name: AsyncMock() for name in WRITES}
    mocks["async_get_snapshot"] = AsyncMock(side_effect=lambda **kwargs: snapshot())
    mocks["async_get_sms_messages"] = AsyncMock(return_value=[])
    for name, mock in mocks.items():
        monkeypatch.setattr(GLiNetApiClient, name, mock)
    return mocks


async def _async_setup(hass):
    entry = mock_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_every_control_reaches_the_client(hass, client) -> None:
    coordinator = (await _async_setup(hass)).runtime_data.coordinator
    calls = {
        "async_set_internet_priority": ("x",),
        "async_set_tailscale": ("enabled", True),
        "async_set_adguard": ("enabled", True),
        "async_set_led": (True,),
        "async_set_wifi_enabled": ("2g", True),
        "async_set_wifi_tx_power": ("2g", "Max"),
        "async_reboot_router": (),
        "async_reconnect_cellular": (),
        "async_mark_all_sms_read": (),
        "async_delete_all_read_sms": (),
        "async_delete_all_sent_sms": (),
    }
    for name, args in calls.items():
        await getattr(coordinator, name)(*args)
        assert client[name].await_count == 1, name


@pytest.mark.parametrize(
    ("error", "expected", "key"),
    [
        (GLiNetError("x"), HomeAssistantError, "communication_error"),
        (ClientError(), HomeAssistantError, "communication_error"),
        (TimeoutError(), HomeAssistantError, "communication_error"),
        (ValueError(), ServiceValidationError, "invalid_value"),
    ],
)
async def test_control_errors_are_translated(
    hass, client, error, expected, key
) -> None:
    coordinator = (await _async_setup(hass)).runtime_data.coordinator
    client["async_set_led"].side_effect = error
    with pytest.raises(expected) as raised:
        await coordinator.async_set_led(True)
    assert raised.value.translation_key == key
    assert raised.value.translation_domain == DOMAIN


async def test_rejected_login_during_action_starts_reauth(hass, client) -> None:
    await _async_setup(hass)
    client["async_delete_sms"].side_effect = GLiNetAuthenticationError("x")
    with pytest.raises(HomeAssistantError) as raised:
        await hass.services.async_call(
            DOMAIN, "delete_sms", {"message_id": "test-id"}, blocking=True
        )
    assert raised.value.translation_key == "auth_failed"
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


async def test_sms_actions_need_hardware(hass, client) -> None:
    client["async_get_snapshot"].side_effect = lambda **kwargs: RouterSnapshot()
    entry = await _async_setup(hass)
    coordinator = entry.runtime_data.coordinator
    for service, data, key in (
        ("delete_sms", {"message_id": "test-id"}, "no_sms_inbox"),
        ("mark_sms_read", {"message_id": "test-id"}, "no_sms_inbox"),
        ("send_sms", {"phone_number": "000", "message": "x"}, "no_sms_modem"),
    ):
        with pytest.raises(ServiceValidationError) as raised:
            await hass.services.async_call(DOMAIN, service, data, blocking=True)
        assert raised.value.translation_key == key
    with pytest.raises(HomeAssistantError) as raised:
        await coordinator.async_reconnect_cellular()
    assert raised.value.translation_key == "no_cellular_modem"


async def test_mark_read_action_refreshes(hass, client) -> None:
    await _async_setup(hass)
    await hass.services.async_call(
        DOMAIN, "mark_sms_read", {"message_id": "test-id"}, blocking=True
    )
    client["async_mark_sms_read"].assert_awaited_once_with(message_id="test-id")


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (GLiNetAuthenticationError("x"), ConfigEntryState.SETUP_ERROR),
        (GLiNetError("x"), ConfigEntryState.SETUP_RETRY),
        (TimeoutError(), ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_failures(hass, client, error, state) -> None:
    client["async_get_snapshot"].side_effect = error
    entry = await _async_setup(hass)
    assert entry.state is state
    reauth = hass.config_entries.flow.async_progress()
    assert bool(reauth) is (state is ConfigEntryState.SETUP_ERROR)


async def test_optional_sms_failure_keeps_update(hass, client) -> None:
    client["async_get_snapshot"].side_effect = lambda **kwargs: RouterSnapshot(
        capabilities={"sms"}
    )
    client["async_get_sms_messages"].side_effect = GLiNetError("x")
    entry = await _async_setup(hass)
    assert entry.runtime_data.coordinator.last_update_success
    client["async_get_sms_messages"].side_effect = GLiNetAuthenticationError("x")
    await entry.runtime_data.coordinator.async_refresh()
    assert not entry.runtime_data.coordinator.last_update_success


async def test_entity_controls_and_availability(hass, client) -> None:
    client["async_get_snapshot"].side_effect = lambda **kwargs: RouterSnapshot(
        values={"modem_bus": "test-bus", "multiwan_mode": "Failover"},
        binary={
            "tailscale_enabled": True,
            "tailscale_lan_enabled": False,
            "adguard_enabled": False,
            "led_enabled": False,
        },
        capabilities={"router", "multiwan", "tailscale", "adguard", "led", "modem"},
    )
    entry = await _async_setup(hass)
    registry = er.async_get(hass)
    for key in ("tailscale_lan_access_control", "adguard_enabled_control"):
        registry.async_update_entity(
            registry.async_get_entity_id("switch", DOMAIN, f"{ROUTER_ID}_{key}"),
            disabled_by=None,
        )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    entities = {
        entity.unique_id.removeprefix(f"{ROUTER_ID}_"): entity
        for platform in async_get_platforms(hass, DOMAIN)
        for entity in platform.entities.values()
    }
    assert entities["tailscale_lan_access_control"].available
    await entities["tailscale_lan_access_control"].async_turn_on()
    await entities["adguard_enabled_control"].async_turn_off()
    await entities["status_leds"].async_turn_on()
    client["async_set_tailscale"].assert_awaited_once_with("lan_enabled", True)
    client["async_set_adguard"].assert_awaited_once_with("enabled", False)
    client["async_set_led"].assert_awaited_once_with(True)
    assert entities["internet_priority"].available
    await entities["internet_priority"].async_select_option("Ethernet before cellular")
    client["async_set_internet_priority"].assert_awaited_once()
    for key, method in (
        ("reboot_router", "async_reboot_router"),
        ("reconnect_cellular", "async_reconnect_cellular"),
        ("mark_all_sms_read", "async_mark_all_sms_read"),
        ("delete_all_read_sms", "async_delete_all_read_sms"),
        ("delete_all_sent_sms", "async_delete_all_sent_sms"),
    ):
        await _button(entry, key).async_press()
        assert client[method].await_count == 1


def _button(entry, key):
    from custom_components.glinet_router.button import BUTTONS, GLiNetButton

    description = next(item for item in BUTTONS if item.key == key)
    return GLiNetButton(entry.runtime_data.coordinator, entry, description)


async def test_send_sms_action_reaches_the_modem(hass, client) -> None:
    await _async_setup(hass)
    await hass.services.async_call(
        DOMAIN, "send_sms", {"phone_number": "000", "message": "x"}, blocking=True
    )
    client["async_send_sms"].assert_awaited_once_with(
        bus="test-bus", phone_number="000", message="x"
    )


async def test_long_sms_is_sent_as_ordered_parts(hass, client) -> None:
    await _async_setup(hass)
    await hass.services.async_call(
        DOMAIN,
        "send_sms",
        {"phone_number": "000", "message": "word " * 60},
        blocking=True,
    )
    bodies = [
        call.kwargs["message"] for call in client["async_send_sms"].await_args_list
    ]
    assert [body[:6] for body in bodies] == ["(1/2) ", "(2/2) "]
    assert all(len(body) <= 160 for body in bodies)


async def test_long_sms_stops_at_the_first_failed_part(hass, client) -> None:
    await _async_setup(hass)
    client["async_send_sms"].side_effect = GLiNetError("x")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "send_sms",
            {"phone_number": "000", "message": "x" * 400},
            blocking=True,
        )
    assert client["async_send_sms"].await_count == 1
