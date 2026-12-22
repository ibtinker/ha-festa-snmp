"""Setup and options screens."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .const import (
    CONF_AWAY_DELAY,
    CONF_COMMUNITY,
    CONF_DEVICES,
    CONF_SCAN_INTERVAL,
    DEFAULT_AWAY_DELAY,
    DEFAULT_COMMUNITY,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .snmp import FestaSnmpError, fetch_client_macs, normalize_mac


def parse_devices(raw: str) -> dict[str, str]:
    """Turn 'Name=MAC' lines into {name: mac}; raise ValueError on a bad line."""
    devices: dict[str, str] = {}
    for line in filter(None, map(str.strip, raw.splitlines())):
        name, _, value = line.rpartition("=")
        name, mac = name.strip(), normalize_mac(value)
        if not name or not mac or name in devices or mac in devices.values():
            raise ValueError(line)
        devices[name] = mac
    return devices


def _seconds(minimum: int, maximum: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=1,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )
    )


def _options_schema(options: Mapping[str, Any], devices_text: str) -> vol.Schema:
    return vol.Schema(
        {
            # A suggested value, unlike a default, lets the box be emptied.
            vol.Optional(
                CONF_DEVICES, description={"suggested_value": devices_text}
            ): TextSelector(TextSelectorConfig(multiline=True)),
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): _seconds(5, 300),
            vol.Required(
                CONF_AWAY_DELAY,
                default=options.get(CONF_AWAY_DELAY, DEFAULT_AWAY_DELAY),
            ): _seconds(0, 900),
        }
    )


def _to_options(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_DEVICES: parse_devices(user_input.get(CONF_DEVICES, "")),
        CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
        CONF_AWAY_DELAY: int(user_input[CONF_AWAY_DELAY]),
    }


def _connected_text(macs: Iterable[str]) -> str:
    return ", ".join(sorted(macs)) or "-"


class FestaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add an AP: connect first, then choose what to track."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._data: dict[str, str] = {}
        self._macs: set[str] = set()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the AP address and community, and test them."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data = {
                CONF_HOST: user_input[CONF_HOST].strip(),
                CONF_COMMUNITY: user_input[CONF_COMMUNITY].strip(),
            }
            await self.async_set_unique_id(self._data[CONF_HOST].lower())
            self._abort_if_unique_id_configured()
            try:
                self._macs = await self.hass.async_add_executor_job(
                    fetch_client_macs, *self._data.values()
                )
            except FestaSnmpError:
                errors["base"] = "cannot_connect"
            else:
                return await self.async_step_devices()

        values = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOST, default=values.get(CONF_HOST, vol.UNDEFINED)
                    ): TextSelector(),
                    vol.Required(
                        CONF_COMMUNITY,
                        default=values.get(CONF_COMMUNITY, DEFAULT_COMMUNITY),
                    ): TextSelector(),
                }
            ),
            errors=errors,
        )

    async def async_step_devices(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which clients to track."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                options = _to_options(user_input)
            except ValueError:
                errors[CONF_DEVICES] = "invalid_devices"
            else:
                return self.async_create_entry(
                    title=f"Festa AP ({self._data[CONF_HOST]})",
                    data=self._data,
                    options=options,
                )

        values = user_input or {}
        return self.async_show_form(
            step_id="devices",
            data_schema=_options_schema(values, values.get(CONF_DEVICES, "")),
            errors=errors,
            description_placeholders={"connected": _connected_text(self._macs)},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return FestaOptionsFlow()


class FestaOptionsFlow(OptionsFlow):
    """Change tracked clients and timing."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show and save the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                return self.async_create_entry(data=_to_options(user_input))
            except ValueError:
                errors[CONF_DEVICES] = "invalid_devices"
            values: Mapping[str, Any] = user_input
            text = user_input.get(CONF_DEVICES, "")
        else:
            values = self.config_entry.options
            text = "\n".join(
                f"{name}={mac}" for name, mac in values.get(CONF_DEVICES, {}).items()
            )

        coordinator = getattr(self.config_entry, "runtime_data", None)
        macs = (coordinator.data if coordinator else None) or set()
        return self.async_show_form(
            step_id="init",
            data_schema=_options_schema(values, text),
            errors=errors,
            description_placeholders={"connected": _connected_text(macs)},
        )
