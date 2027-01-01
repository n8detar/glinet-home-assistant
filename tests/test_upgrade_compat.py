"""Pin what existing installations depend on to the values released on main.

main_entities.json was generated from the description tables at commit ecfb792.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.glinet_router.api import GLiNetApiClient
from custom_components.glinet_router.const import DOMAIN, EVENT_SMS_RECEIVED
from custom_components.glinet_router.models import RouterSnapshot
from custom_components.glinet_router.util import router_unique_id

from .common import ROUTER_ID, mock_entry

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

ROOT = Path(__file__).parent
MAIN = json.loads((ROOT / "main_entities.json").read_text())
ADDED_SINCE_MAIN = {
    ("button", f"{ROUTER_ID}_delete_all_sent_sms"): "Delete all sent SMS"
}
COMPONENT = ROOT.parent / "custom_components" / "glinet_router"
CAPABILITIES = {
    "router",
    "multiwan",
    "modem",
    "sms",
    "sms_inbox",
    "tailscale",
    "adguard",
    "led",
    "wifi_2g_control",
    "wifi_5g_control",
    "wifi_2g_tx_power",
    "wifi_5g_tx_power",
}


def full_snapshot() -> RouterSnapshot:
    """Return a snapshot that supports every entity."""
    return RouterSnapshot(
        values=dict.fromkeys(MAIN["sensor"]),
        binary=dict.fromkeys(MAIN["binary_sensor"], False),
        device={"model": "x3000"},
        capabilities=set(CAPABILITIES),
    )


async def _async_setup(hass, monkeypatch, snapshot):
    monkeypatch.setattr(
        GLiNetApiClient, "async_get_snapshot", AsyncMock(return_value=snapshot)
    )
    monkeypatch.setattr(
        GLiNetApiClient, "async_get_sms_messages", AsyncMock(return_value=[])
    )
    entry = mock_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_unique_ids_names_and_device_match_main(hass, monkeypatch) -> None:
    entry = await _async_setup(hass, monkeypatch, full_snapshot())
    registered = {
        (item.domain, item.unique_id): item.original_name
        for item in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
    }
    assert (
        registered
        == {
            (platform, f"{ROUTER_ID}_{key}"): value["name"]
            for platform, entities in MAIN.items()
            for key, value in entities.items()
        }
        | ADDED_SINCE_MAIN
    )
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert [device.identifiers for device in devices] == [{(DOMAIN, ROUTER_ID)}]


def test_icons_match_main() -> None:
    icons = json.loads((COMPONENT / "icons.json").read_text())["entity"]
    for platform, entities in MAIN.items():
        for key, value in entities.items():
            icon = icons.get(platform, {}).get(key, {}).get("default")
            assert icon == value["icon"], (platform, key)


def test_translations_match_strings() -> None:
    assert (COMPONENT / "strings.json").read_text() == (
        COMPONENT / "translations" / "en.json"
    ).read_text()


@pytest.mark.parametrize(
    ("info", "seed"),
    [
        ({"serial": "TEST-SERIAL", "mac": "TEST-MAC"}, "TEST-SERIAL"),
        ({"serial_number": "TEST-SERIAL"}, "TEST-SERIAL"),
        ({"mac_address": "TEST-MAC"}, "TEST-MAC"),
        ({}, "router.test"),
    ],
)
def test_config_entry_unique_id_is_unchanged(info, seed) -> None:
    import hashlib

    expected = hashlib.sha256(seed.encode()).hexdigest()[:20]
    assert router_unique_id(info, "Router.Test") == expected


def test_option_keys_actions_and_event_are_unchanged() -> None:
    from custom_components.glinet_router import const

    assert {
        const.CONF_SCAN_INTERVAL,
        const.CONF_TRACK_CLIENTS,
        const.CONF_TRACK_WIRED_CLIENTS,
        const.CONF_DETECTION_TIME,
        const.CONF_IGNORE_LOCAL_MAC,
    } == {
        "scan_interval",
        "track_clients",
        "track_wired_clients",
        "detection_time",
        "ignore_local_mac",
    }
    assert EVENT_SMS_RECEIVED == "glinet_router_sms_received"
    assert {const.SERVICE_SEND_SMS, const.SERVICE_MARK_SMS_READ} == {
        "send_sms",
        "mark_sms_read",
    }
    assert const.SERVICE_DELETE_SMS == "delete_sms"


async def test_capability_appearing_later_adds_entities_once(hass, monkeypatch) -> None:
    empty = RouterSnapshot(device={"model": "x3000"})
    entry = await _async_setup(hass, monkeypatch, empty)
    registry = er.async_get(hass)
    assert not er.async_entries_for_config_entry(registry, entry.entry_id)

    coordinator = entry.runtime_data.coordinator
    for _ in range(2):
        coordinator.async_set_updated_data(full_snapshot())
        await hass.async_block_till_done()

    assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == sum(
        len(entities) for entities in MAIN.values()
    ) + len(ADDED_SINCE_MAIN)
