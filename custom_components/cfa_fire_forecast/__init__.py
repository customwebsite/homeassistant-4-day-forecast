"""CFA Fire Forecast integration for Home Assistant.

Fire danger ratings and Total Fire Ban status for the Country Fire Authority
(CFA) Victoria fire districts, plus Heat Health Alerts and thunderstorm
asthma forecasts from the VicEmergency feed.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType

from .const import CONF_DISTRICT, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN
from .coordinator import CfaFireForecastCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_CARD_FILE = "cfa-fire-forecast-card.js"
_CARD_REGISTERED_KEY = "card_registered"
_COORDINATOR_KEY = "coordinator"
_MIDNIGHT_UNSUB_KEY = "midnight_unsub"


@dataclass
class CfaRuntimeData:
    """Per-entry runtime data."""

    coordinator: CfaFireForecastCoordinator
    district_slug: str


type CfaConfigEntry = ConfigEntry[CfaRuntimeData]


def _version() -> str:
    manifest = Path(__file__).with_name("manifest.json")
    try:
        return json.loads(manifest.read_text(encoding="utf-8")).get("version", "0")
    except (OSError, ValueError):
        return "0"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the component (once): serve and register the Lovelace card."""
    domain_data = hass.data.setdefault(DOMAIN, {})

    www_path = Path(__file__).with_name("www")
    if not www_path.is_dir():
        return True

    await hass.http.async_register_static_paths(
        [StaticPathConfig(url_path=f"/{DOMAIN}_ui", path=str(www_path), cache_headers=True)]
    )
    version = await hass.async_add_executor_job(_version)
    # Version in the URL so browsers fetch the new card after an upgrade.
    resource_url = f"/{DOMAIN}_ui/{_CARD_FILE}?v={version}"

    async def _register_card(_event: Event | None = None) -> None:
        """Add or update the card's Lovelace resource (storage-mode dashboards)."""
        if domain_data.get(_CARD_REGISTERED_KEY):
            return
        ll_data = hass.data.get("lovelace")
        resources = getattr(ll_data, "resources", None)
        if resources is None and isinstance(ll_data, dict):
            resources = ll_data.get("resources")
        if resources is None or not hasattr(resources, "async_create_item"):
            return  # YAML-mode resources: user adds the card manually
        try:
            if hasattr(resources, "loaded") and not resources.loaded:
                await resources.async_load()
                resources.loaded = True
            for res in resources.async_items():
                url = res.get("url", "")
                if _CARD_FILE in url and f"/{DOMAIN}_ui/" in url:
                    if url != resource_url:
                        await resources.async_update_item(
                            res["id"], {"res_type": "module", "url": resource_url}
                        )
                        _LOGGER.info("Updated Lovelace card resource to %s", resource_url)
                    domain_data[_CARD_REGISTERED_KEY] = True
                    return
            await resources.async_create_item({"res_type": "module", "url": resource_url})
            domain_data[_CARD_REGISTERED_KEY] = True
            _LOGGER.info("Registered Lovelace card resource %s", resource_url)
        except Exception:  # noqa: BLE001 - never fail setup over the card
            _LOGGER.debug("Could not register the Lovelace card", exc_info=True)

    if hass.is_running:
        hass.async_create_task(_register_card())
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _register_card)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CfaConfigEntry) -> bool:
    """Set up one fire district.

    All district entries share one coordinator, so the combined CFA feed and
    the VicEmergency feed are each fetched once per poll.
    """
    domain_data = hass.data.setdefault(DOMAIN, {})
    district_slug: str = entry.data[CONF_DISTRICT]
    scan_interval: int = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

    coordinator: CfaFireForecastCoordinator | None = domain_data.get(_COORDINATOR_KEY)
    if coordinator is None:
        coordinator = CfaFireForecastCoordinator(hass, scan_interval)
        domain_data[_COORDINATOR_KEY] = coordinator

        @callback
        def _at_midnight(_now) -> None:
            """Re-evaluate entities so 'today' rolls over even without a poll."""
            coordinator.async_update_listeners()
            hass.async_create_task(coordinator.async_request_refresh())

        domain_data[_MIDNIGHT_UNSUB_KEY] = async_track_time_change(
            hass, _at_midnight, hour=0, minute=0, second=30
        )
    elif coordinator.update_interval and scan_interval < coordinator.update_interval.total_seconds():
        # Shortest interval across entries wins
        coordinator.update_interval_seconds(scan_interval)

    coordinator.add_district(district_slug)

    if not coordinator.data or district_slug not in coordinator.data:
        await coordinator.async_refresh()
    if not coordinator.data or district_slug not in coordinator.data:
        coordinator.remove_district(district_slug)
        _cleanup_coordinator(hass)
        raise ConfigEntryNotReady(
            f"No CFA fire danger data yet: {coordinator.last_error or 'unknown error'}"
        )

    entry.runtime_data = CfaRuntimeData(coordinator=coordinator, district_slug=district_slug)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: CfaConfigEntry) -> None:
    """Options changed: reload the entry."""
    await hass.config_entries.async_reload(entry.entry_id)


@callback
def _cleanup_coordinator(hass: HomeAssistant) -> None:
    """Drop the shared coordinator once no district uses it."""
    domain_data = hass.data.get(DOMAIN, {})
    coordinator: CfaFireForecastCoordinator | None = domain_data.get(_COORDINATOR_KEY)
    if coordinator is None or coordinator.tracked_districts:
        return
    domain_data.pop(_COORDINATOR_KEY, None)
    unsub: CALLBACK_TYPE | None = domain_data.pop(_MIDNIGHT_UNSUB_KEY, None)
    if unsub:
        unsub()
    hass.async_create_task(coordinator.async_shutdown())
    _LOGGER.debug("Removed shared coordinator (no districts tracked)")


async def async_unload_entry(hass: HomeAssistant, entry: CfaConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry.runtime_data.coordinator.remove_district(entry.runtime_data.district_slug)
        _cleanup_coordinator(hass)
    return unload_ok
