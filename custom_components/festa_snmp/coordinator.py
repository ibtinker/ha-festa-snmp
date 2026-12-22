"""Polls one Festa AP and decides which clients count as connected."""

from __future__ import annotations

from datetime import timedelta
import logging
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_AWAY_DELAY,
    CONF_COMMUNITY,
    CONF_SCAN_INTERVAL,
    DEFAULT_AWAY_DELAY,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .snmp import FestaSnmpError, fetch_client_macs

_LOGGER = logging.getLogger(__name__)

type FestaConfigEntry = ConfigEntry[FestaCoordinator]


class FestaCoordinator(DataUpdateCoordinator[set[str]]):
    """Data is the set of MACs seen within the away delay."""

    config_entry: FestaConfigEntry

    def __init__(self, hass: HomeAssistant, entry: FestaConfigEntry) -> None:
        """Set up polling from the config entry."""
        self.host: str = entry.data[CONF_HOST]
        self._community: str = entry.data[CONF_COMMUNITY]
        self._away_delay: int = entry.options.get(CONF_AWAY_DELAY, DEFAULT_AWAY_DELAY)
        self._last_seen: dict[str, float] = {}
        self._last_success: float | None = None
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {self.host}",
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )

    async def _async_update_data(self) -> set[str]:
        try:
            macs = await self.hass.async_add_executor_job(
                fetch_client_macs, self.host, self._community
            )
        except FestaSnmpError as err:
            # A silent AP says nothing about who is home. Ride out short gaps,
            # then become unavailable, which a Person ignores.
            if (
                self._last_success is not None
                and monotonic() - self._last_success <= self._away_delay
            ):
                return self.data
            raise UpdateFailed(f"Festa AP {self.host}: {err}") from err

        now = monotonic()
        self._last_success = now
        self._last_seen.update(dict.fromkeys(macs, now))
        self._last_seen = {
            mac: seen
            for mac, seen in self._last_seen.items()
            if mac in macs or now - seen < self._away_delay
        }
        return set(self._last_seen)
