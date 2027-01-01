"""Client device trackers for GL.iNet Router."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, override

from homeassistant.components.device_tracker import ScannerEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GLiNetConfigEntry, GLiNetCoordinator
from .models import RouterClient

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GLiNetConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up coordinator-backed client trackers."""
    coordinator = entry.runtime_data.coordinator
    known_macs: set[str] = set()
    unique_id_prefix = f"{entry.unique_id or entry.entry_id}_client_"

    @callback
    def async_add_new_entities() -> None:
        if not coordinator.track_clients:
            return
        candidate_macs = {
            mac for mac, client in coordinator.data.clients.items() if client.connected
        }
        registry = er.async_get(hass)
        candidate_macs.update(
            entity.unique_id.removeprefix(unique_id_prefix)
            for entity in registry.entities.values()
            if entity.platform == DOMAIN
            and entity.domain == "device_tracker"
            and entity.config_entry_id == entry.entry_id
            and entity.unique_id.startswith(unique_id_prefix)
        )
        new_macs = candidate_macs - known_macs
        if not new_macs:
            return
        known_macs.update(new_macs)
        async_add_entities(
            GLiNetClientTracker(coordinator, entry, mac, known_macs)
            for mac in sorted(new_macs)
        )

    async_add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(async_add_new_entities))


class GLiNetClientTracker(CoordinatorEntity[GLiNetCoordinator], ScannerEntity):
    """A router client using UniFi-style scanner semantics."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(
        self,
        coordinator: GLiNetCoordinator,
        entry: GLiNetConfigEntry,
        mac: str,
        known_macs: set[str],
    ) -> None:
        super().__init__(coordinator)
        self._entry_id = entry.entry_id
        self._mac = mac
        self._known_macs = known_macs
        router_id = entry.unique_id or entry.entry_id
        self._client_unique_id = f"{router_id}_client_{mac}"
        self._attr_unique_id = self._client_unique_id
        # The same device Home Assistant would otherwise make up for a tracker
        # without one, which it stops doing in 2027.11.
        connections = {(dr.CONNECTION_NETWORK_MAC, mac)}
        client = coordinator.data.clients.get(mac)
        name = client.name if client else None
        if not name and not dr.async_get(coordinator.hass).async_get_devices(
            connections=connections, config_entry_id=entry.entry_id
        ):
            name = mac
        self._attr_device_info = (
            DeviceInfo(connections=connections, name=name)
            if name
            else DeviceInfo(connections=connections)
        )
        self._device_name = name

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Rename the device, which names this entity, when the client is renamed."""
        client = self._client
        if client and client.name and client.name != self._device_name:
            self._device_name = client.name
            dr.async_get(self.hass).async_get_or_create(
                config_entry_id=self._entry_id,
                connections={(dr.CONNECTION_NETWORK_MAC, self._mac)},
                name=client.name,
            )
        super()._handle_coordinator_update()

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Allow a deleted client to be tracked again when it reconnects."""
        if er.async_get(self.hass).async_get(self.entity_id) is None:
            self._known_macs.discard(self._mac)
        await super().async_will_remove_from_hass()

    @property
    def _client(self) -> RouterClient | None:
        return self.coordinator.data.clients.get(self._mac)

    @property
    @override
    def available(self) -> bool:
        return super().available

    @property
    @override
    def entity_registry_enabled_default(self) -> bool:
        """Keep newly discovered GL.iNet clients enabled by default."""
        return True

    @property
    @override
    def is_connected(self) -> bool:
        client = self._client
        return bool(client and client.connected)

    @property
    @override
    def mac_address(self) -> str:
        return self._mac

    @property
    @override
    def unique_id(self) -> str:
        """Return a router-scoped client identity instead of the bare MAC."""
        return self._client_unique_id

    @property
    @override
    def ip_address(self) -> str | None:
        client = self._client
        return client.ip_address if client else None

    @property
    @override
    def hostname(self) -> str | None:
        client = self._client
        return client.name if client else None

    @property
    @override
    def extra_state_attributes(self) -> Mapping[str, Any]:
        client = self._client
        if client is None:
            return {}
        if client.remote:
            connection_type = "remote"
        elif client.interface == "cable":
            connection_type = "wired"
        elif client.interface in {"2.4G", "5G"}:
            connection_type = "wireless"
        else:
            connection_type = "unknown"
        return {
            "connection_type": connection_type,
            "interface": client.interface,
            "blocked": client.blocked,
            "remote": client.remote,
        }
