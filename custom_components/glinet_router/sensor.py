"""Sensor platform for the GL.iNet Router integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    SIGNAL_STRENGTH_DECIBELS,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfInformation,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GLiNetCoordinator
from .entity import GLiNetEntity, async_add_when_supported

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class GLiNetSensorDescription(SensorEntityDescription):
    """Describe a GL.iNet sensor."""

    value_fn: Callable[[dict[str, Any]], Any] = lambda values: None


def _value(key: str) -> Callable[[dict[str, Any]], Any]:
    return lambda values: values.get(key)


SENSORS: tuple[GLiNetSensorDescription, ...] = (
    GLiNetSensorDescription(
        key="uptime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_value("uptime"),
    ),
    GLiNetSensorDescription(
        key="cpu_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_value("cpu_temperature"),
    ),
    *tuple(
        GLiNetSensorDescription(
            key=key,
            state_class=SensorStateClass.MEASUREMENT,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=_value(key),
        )
        for key in ("load_1m", "load_5m", "load_15m")
    ),
    *tuple(
        GLiNetSensorDescription(
            key=key,
            native_unit_of_measurement=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=_value(key),
        )
        for key in ("memory_usage", "flash_usage")
    ),
    *tuple(
        GLiNetSensorDescription(
            key=key,
            device_class=SensorDeviceClass.DATA_SIZE,
            native_unit_of_measurement=UnitOfInformation.BYTES,
            suggested_unit_of_measurement=suggested_unit,
            state_class=SensorStateClass.MEASUREMENT,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=_value(key),
        )
        for key, suggested_unit in (
            ("memory_free", UnitOfInformation.MEGABYTES),
            ("memory_total", UnitOfInformation.MEGABYTES),
            ("flash_free", UnitOfInformation.GIGABYTES),
            ("flash_total", UnitOfInformation.GIGABYTES),
        )
    ),
    GLiNetSensorDescription(
        key="fan_rpm",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_value("fan_rpm"),
    ),
    *tuple(
        GLiNetSensorDescription(key=key, value_fn=_value(key))
        for key in (
            "active_wan",
            "multiwan_mode",
            "multiwan_sensitivity",
            "active_sim",
            "cellular_carrier",
            "cellular_network_type",
            "cellular_bands",
            "cellular_downlink_bandwidth",
        )
    ),
    *tuple(
        GLiNetSensorDescription(
            key=key,
            device_class=SensorDeviceClass.SIGNAL_STRENGTH,
            native_unit_of_measurement=unit,
            state_class=SensorStateClass.MEASUREMENT,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            value_fn=_value(key),
        )
        for key, unit in (
            ("cellular_rsrp", SIGNAL_STRENGTH_DECIBELS_MILLIWATT),
            ("cellular_rsrq", SIGNAL_STRENGTH_DECIBELS),
            ("cellular_sinr", SIGNAL_STRENGTH_DECIBELS),
            ("cellular_rssi", SIGNAL_STRENGTH_DECIBELS_MILLIWATT),
        )
    ),
    GLiNetSensorDescription(
        key="cellular_traffic_total",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=_value("cellular_traffic_total"),
    ),
    *tuple(
        GLiNetSensorDescription(
            key=key,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=_value(key),
        )
        for key in (
            "unread_sms",
            "online_clients",
            "wireless_clients",
            "wired_clients",
            "wifi_radios_enabled",
            "vpn_tunnels",
            "firewall_rules",
            "port_forwards",
        )
    ),
    *tuple(
        GLiNetSensorDescription(
            key=key,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            value_fn=_value(key),
        )
        for key in (
            "router_mode",
            "tailscale_status_code",
            "ddns_status_code",
            "zerotier_status_code",
        )
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up GL.iNet sensors."""
    coordinator: GLiNetCoordinator = entry.runtime_data.coordinator
    async_add_when_supported(
        entry,
        coordinator,
        async_add_entities,
        SENSORS,
        lambda description: description.key in coordinator.data.values,
        lambda description: GLiNetSensor(coordinator, entry, description),
    )


class GLiNetSensor(GLiNetEntity, SensorEntity):
    """A privacy-safe GL.iNet sensor."""

    entity_description: GLiNetSensorDescription

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data.values)
