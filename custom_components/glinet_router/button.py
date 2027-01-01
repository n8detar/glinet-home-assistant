"""Button platform for explicitly enabled disruptive GL.iNet controls."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.button import (
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GLiNetConfigEntry
from .entity import GLiNetEntity, async_add_when_supported

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class GLiNetButtonDescription(ButtonEntityDescription):
    """Describe a disruptive, capability-gated router action."""

    action: str
    required_capability: str
    discovery_capability: str | None = None


BUTTONS: tuple[GLiNetButtonDescription, ...] = (
    GLiNetButtonDescription(
        key="reboot_router",
        action="reboot_router",
        required_capability="router",
        device_class=ButtonDeviceClass.RESTART,
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
    GLiNetButtonDescription(
        key="reconnect_cellular",
        action="reconnect_cellular",
        required_capability="modem",
        device_class=ButtonDeviceClass.RESTART,
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
    GLiNetButtonDescription(
        key="mark_all_sms_read",
        action="mark_all_sms_read",
        required_capability="sms_inbox",
        discovery_capability="sms",
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
    GLiNetButtonDescription(
        key="delete_all_read_sms",
        action="delete_all_read_sms",
        required_capability="sms_inbox",
        discovery_capability="sms",
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
    GLiNetButtonDescription(
        key="delete_all_sent_sms",
        action="delete_all_sent_sms",
        required_capability="sms_inbox",
        discovery_capability="sms",
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GLiNetConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up GL.iNet buttons."""
    coordinator = entry.runtime_data.coordinator
    async_add_when_supported(
        entry,
        coordinator,
        async_add_entities,
        BUTTONS,
        lambda description: (
            (description.discovery_capability or description.required_capability)
            in coordinator.data.capabilities
        ),
        lambda description: GLiNetButton(coordinator, entry, description),
    )


class GLiNetButton(GLiNetEntity, ButtonEntity):
    """An explicitly enabled disruptive router action."""

    entity_description: GLiNetButtonDescription

    @property
    def available(self) -> bool:
        """Expose the button only while its mutation capability is verified."""
        return (
            super().available
            and self.entity_description.required_capability
            in self.coordinator.data.capabilities
        )

    async def async_press(self) -> None:
        """Execute the selected disruptive action."""
        if self.entity_description.action == "reboot_router":
            await self.coordinator.async_reboot_router()
        elif self.entity_description.action == "reconnect_cellular":
            await self.coordinator.async_reconnect_cellular()
        elif self.entity_description.action == "mark_all_sms_read":
            await self.coordinator.async_mark_all_sms_read()
        elif self.entity_description.action == "delete_all_sent_sms":
            await self.coordinator.async_delete_all_sent_sms()
        else:
            await self.coordinator.async_delete_all_read_sms()
