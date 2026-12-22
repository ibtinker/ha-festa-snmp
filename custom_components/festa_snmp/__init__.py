"""The TP-Link Festa SNMP Tracker integration."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CONF_DEVICES
from .coordinator import FestaConfigEntry, FestaCoordinator
from .device_tracker import tracker_unique_id

PLATFORMS = [Platform.DEVICE_TRACKER]


async def async_setup_entry(hass: HomeAssistant, entry: FestaConfigEntry) -> bool:
    """Set up one Festa AP."""
    coordinator = FestaCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # Drop trackers whose MAC was removed from the options.
    registry = er.async_get(hass)
    wanted = {
        tracker_unique_id(entry.entry_id, mac)
        for mac in entry.options.get(CONF_DEVICES, {}).values()
    }
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id not in wanted:
            registry.async_remove(entity.entity_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FestaConfigEntry) -> bool:
    """Unload one Festa AP."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_options_updated(hass: HomeAssistant, entry: FestaConfigEntry) -> None:
    """Reload so that changed options take effect."""
    await hass.config_entries.async_reload(entry.entry_id)
