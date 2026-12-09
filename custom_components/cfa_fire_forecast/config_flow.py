"""Config flow for CFA Fire Forecast integration."""

from __future__ import annotations

from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CFA_COMBINED_RSS_URL,
    VICEMERGENCY_URL,
    CONF_DISTRICT,
    CONF_FORECAST_DAYS,
    CONF_SCAN_INTERVAL,
    DEFAULT_FORECAST_DAYS,
    DEFAULT_SCAN_INTERVAL,
    DISTRICTS,
    DOMAIN,
)
from .parser import nearest_district


class CfaFireForecastConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for CFA Fire Forecast."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the initial step — choose a fire district."""
        errors: dict[str, str] = {}

        if user_input is not None:
            district = user_input[CONF_DISTRICT]

            # Prevent duplicate entries for the same district
            await self.async_set_unique_id(f"cfa_{district}")
            self._abort_if_unique_id_configured()

            # Check that at least one data source is reachable
            if not await self._can_connect():
                errors["base"] = "cannot_connect"

            if not errors:
                return self.async_create_entry(
                    title=f"CFA – {DISTRICTS[district]}",
                    data={CONF_DISTRICT: district},
                )

        # Default to the district nearest the Home Assistant home location
        detected = nearest_district(
            self.hass.config.latitude, self.hass.config.longitude
        )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DISTRICT, default=detected or "central"): vol.In(
                        DISTRICTS
                    ),
                }
            ),
            description_placeholders={
                "detected": DISTRICTS[detected] if detected else "none (home is outside Victoria)",
            },
            errors=errors,
        )

    async def _can_connect(self) -> bool:
        """True if the CFA or the VicEmergency feed answers."""
        session = async_get_clientsession(self.hass)
        for url in (CFA_COMBINED_RSS_URL, VICEMERGENCY_URL):
            try:
                async with session.get(
                    url, timeout=aiohttp.ClientTimeout(total=15)
                ) as resp:
                    if resp.status == 200:
                        return True
            except (aiohttp.ClientError, TimeoutError):
                continue
        return False

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> CfaFireForecastOptionsFlow:
        """Return the options flow handler."""
        return CfaFireForecastOptionsFlow()


class CfaFireForecastOptionsFlow(config_entries.OptionsFlow):
    """Handle options for CFA Fire Forecast."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_interval = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        current_days = self.config_entry.options.get(
            CONF_FORECAST_DAYS, DEFAULT_FORECAST_DAYS
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SCAN_INTERVAL,
                        default=current_interval,
                    ): vol.All(vol.Coerce(int), vol.Range(min=300, max=86400)),
                    vol.Optional(
                        CONF_FORECAST_DAYS,
                        default=current_days,
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=4)),
                }
            ),
        )
