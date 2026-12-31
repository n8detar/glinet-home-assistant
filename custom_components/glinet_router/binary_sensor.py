"""Binary sensor platform for the GL.iNet Router integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GLiNetCoordinator
from .entity import GLiNetEntity, async_add_when_supported

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class GLiNetBinarySensorDescription(BinarySensorEntityDescription):
    """Describe a GL.iNet binary sensor."""

    data_key: str


BINARY_SENSORS: tuple[GLiNetBinarySensorDescription, ...] = (
    *tuple(
        GLiNetBinarySensorDescription(
            key=key,
            data_key=key,
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
        )
        for key in (
            "internet_connected",
            "cellular_connected",
            "repeater_healthy",
            "ethernet_1_healthy",
            "cellular_healthy",
            "tethering_healthy",
            "ethernet_2_healthy",
            "tailscale_connected",
        )
    ),
    GLiNetBinarySensorDescription(
        key="vpn_client_enabled", data_key="vpn_client_enabled"
    ),
    GLiNetBinarySensorDescription(
        key="adguard_running",
        data_key="adguard_running",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    GLiNetBinarySensorDescription(
        key="time_synchronized",
        data_key="time_synchronized",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    GLiNetBinarySensorDescription(
        key="fan_running",
        data_key="fan_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    *tuple(
        GLiNetBinarySensorDescription(
            key=key,
            data_key=key,
            entity_category=EntityCategory.DIAGNOSTIC,
        )
        for key in (
            "wifi_2g_enabled",
            "wifi_5g_enabled",
            "ddns_enabled",
            "zerotier_enabled",
            "service_wgserver_running",
            "service_ovpnserver_running",
            "service_tor_running",
        )
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up GL.iNet binary sensors."""
    coordinator: GLiNetCoordinator = entry.runtime_data.coordinator
    async_add_when_supported(
        entry,
        coordinator,
        async_add_entities,
        BINARY_SENSORS,
        lambda description: description.data_key in coordinator.data.binary,
        lambda description: GLiNetBinarySensor(coordinator, entry, description),
    )


class GLiNetBinarySensor(GLiNetEntity, BinarySensorEntity):
    """A privacy-safe GL.iNet binary sensor."""

    entity_description: GLiNetBinarySensorDescription

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.binary.get(self.entity_description.data_key)
