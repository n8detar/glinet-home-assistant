"""Base entity for the GL.iNet Router integration."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import GLiNetCoordinator


@callback
def async_add_when_supported[DescriptionT: EntityDescription](
    entry: ConfigEntry,
    coordinator: GLiNetCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
    descriptions: Iterable[DescriptionT],
    supported: Callable[[DescriptionT], bool],
    factory: Callable[[DescriptionT], Entity],
) -> None:
    """Add each entity once, as soon as the router reports support for it."""
    pending = list(descriptions)

    @callback
    def async_add_new() -> None:
        ready = [item for item in pending if supported(item)]
        if not ready:
            return
        for item in ready:
            pending.remove(item)
        async_add_entities([factory(item) for item in ready])

    async_add_new()
    entry.async_on_unload(coordinator.async_add_listener(async_add_new))


class GLiNetEntity(CoordinatorEntity[GLiNetCoordinator]):
    """Base coordinator-backed GL.iNet entity."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: GLiNetCoordinator,
        entry: ConfigEntry,
        description: EntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_translation_key = description.key
        router_id = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{router_id}_{description.key}"
        snapshot = coordinator.data
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, router_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model=snapshot.device.get("model", "GL.iNet Router"),
            sw_version=snapshot.device.get("firmware"),
            hw_version=snapshot.device.get("modem"),
            configuration_url=coordinator.client.endpoint.rsplit("/rpc", 1)[0],
        )
