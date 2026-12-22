"""Device trackers for clients of a Festa AP."""

from __future__ import annotations

from homeassistant.components.device_tracker import ScannerEntity, SourceType
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICES
from .coordinator import FestaConfigEntry, FestaCoordinator


def tracker_unique_id(entry_id: str, mac: str) -> str:
    """Return the unique ID of a tracker; the same phone may be on several APs."""
    return f"{entry_id}_{mac.replace(':', '').lower()}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FestaConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create one tracker per configured MAC."""
    async_add_entities(
        FestaTracker(entry.runtime_data, entry.entry_id, name, mac)
        for name, mac in entry.options.get(CONF_DEVICES, {}).items()
    )


class FestaTracker(CoordinatorEntity[FestaCoordinator], ScannerEntity):
    """Home while the client is connected to this AP."""

    _attr_source_type = SourceType.ROUTER

    def __init__(
        self, coordinator: FestaCoordinator, entry_id: str, name: str, mac: str
    ) -> None:
        """Initialize the tracker."""
        super().__init__(coordinator)
        self._attr_name = name
        self._attr_mac_address = mac
        self._tracker_unique_id = tracker_unique_id(entry_id, mac)

    # ScannerEntity uses the bare MAC as unique ID and creates trackers disabled
    # when no other integration knows the MAC, so both are overridden here.
    @property
    def unique_id(self) -> str:
        """Return the unique ID."""
        return self._tracker_unique_id

    @property
    def entity_registry_enabled_default(self) -> bool:
        """Enable every tracker the user asked for."""
        return True

    @property
    def is_connected(self) -> bool:
        """Return whether the client is on this AP."""
        return self._attr_mac_address in self.coordinator.data
