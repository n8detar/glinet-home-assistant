"""Client trackers keep their identity across the upgrade and can be removed."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router import async_remove_config_entry_device
from custom_components.glinet_router.api import GLiNetApiClient
from custom_components.glinet_router.models import RouterClient, RouterSnapshot

from .common import ROUTER_ID, mock_entry

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

SHARED, OLD, NEW, UNNAMED = (f"02:00:00:00:00:0{index}" for index in range(1, 5))


def _client(mac: str, name: str | None, connected: bool) -> RouterClient:
    return RouterClient(mac, name, None, connected, None, False, False)


async def test_client_trackers_keep_their_ids_and_use_the_device_name(
    hass, monkeypatch, caplog
) -> None:
    """Entity and unique IDs are those recorded at ecfb792; names come from devices."""
    snapshot = RouterSnapshot(
        clients={
            SHARED: _client(SHARED, "phone", True),
            OLD: _client(OLD, None, False),
            NEW: _client(NEW, "new", True),
            UNNAMED: _client(UNNAMED, None, True),
        }
    )
    monkeypatch.setattr(
        GLiNetApiClient, "async_get_snapshot", AsyncMock(return_value=snapshot)
    )
    entry = mock_entry()
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain="other")
    other.add_to_hass(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    # One client already known to another integration, both already registered.
    shared = devices.async_get_or_create(
        config_entry_id=other.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, SHARED)},
        name="Other phone",
    )
    for mac, object_id, device_id in (
        (SHARED, "my_phone", shared.id),
        (OLD, "old_box", None),
    ):
        entities.async_get_or_create(
            "device_tracker",
            "glinet_router",
            f"{ROUTER_ID}_client_{mac}",
            config_entry=entry,
            suggested_object_id=object_id,
            device_id=device_id,
        )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    found = {}
    for mac, object_id, name in (
        (SHARED, "my_phone", "phone"),
        (OLD, "old_box", OLD),
        (NEW, "new", "new"),
        (UNNAMED, "02_00_00_00_00_04", UNNAMED),
    ):
        entity_id = f"device_tracker.{object_id}"
        registered = entities.async_get(entity_id)
        assert registered.unique_id == f"{ROUTER_ID}_client_{mac}"
        assert registered.has_entity_name
        assert registered.original_name is None
        assert hass.states.get(entity_id).attributes["friendly_name"] == name
        assert registered.disabled_by is None
        found[mac] = devices.async_get(registered.device_id)
        assert found[mac].name == name
        assert found[mac].connections == {(dr.CONNECTION_NETWORK_MAC, mac)}
    assert devices.async_get(shared.id).name == "Other phone"
    assert "does not provide device info" not in caplog.text

    assert not await async_remove_config_entry_device(hass, entry, found[NEW])
    assert await async_remove_config_entry_device(hass, entry, found[OLD])
    router = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("glinet_router", ROUTER_ID)},
    )
    assert not await async_remove_config_entry_device(hass, entry, router)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not await async_remove_config_entry_device(hass, entry, found[OLD])


async def test_deleted_client_returns_when_it_reconnects(hass, monkeypatch) -> None:
    get_snapshot = AsyncMock(
        return_value=RouterSnapshot(clients={NEW: _client(NEW, "new", True)})
    )
    monkeypatch.setattr(GLiNetApiClient, "async_get_snapshot", get_snapshot)
    entry = mock_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    devices, entities = dr.async_get(hass), er.async_get(hass)
    coordinator = entry.runtime_data.coordinator
    unique_id = f"{ROUTER_ID}_client_{NEW}"

    get_snapshot.return_value = RouterSnapshot(
        clients={NEW: _client(NEW, "new", False)}
    )
    await coordinator.async_refresh()
    device_id = entities.async_get("device_tracker.new").device_id
    devices.async_remove_device(device_id)
    await hass.async_block_till_done()
    assert not entities.async_get_entity_id(
        "device_tracker", "glinet_router", unique_id
    )

    get_snapshot.return_value = RouterSnapshot(clients={NEW: _client(NEW, "new", True)})
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert entities.async_get_entity_id("device_tracker", "glinet_router", unique_id)


async def test_renamed_client_renames_its_device_and_tracker(hass, monkeypatch) -> None:
    get_snapshot = AsyncMock(
        return_value=RouterSnapshot(clients={NEW: _client(NEW, None, True)})
    )
    monkeypatch.setattr(GLiNetApiClient, "async_get_snapshot", get_snapshot)
    entry = mock_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = "device_tracker.02_00_00_00_00_03"
    assert hass.states.get(entity_id).attributes["friendly_name"] == NEW

    get_snapshot.return_value = RouterSnapshot(
        clients={NEW: _client(NEW, "laptop", True)}
    )
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).attributes["friendly_name"] == "laptop"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert [device.name for device in devices] == ["laptop"]
