"""Binary sensors for the CFA Fire Forecast integration.

Clean on/off entities to automate on: Total Fire Ban and elevated
(Extreme or Catastrophic) fire danger, for today and tomorrow.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CfaConfigEntry
from .const import ELEVATED_RATINGS
from .coordinator import CfaFireForecastCoordinator
from .entity import DAY_FRIENDLY, DAY_LABELS, CfaEntity, district_url

PARALLEL_UPDATES = 0

# Today and tomorrow, as in the widget's alerts
_DAYS = (0, 1)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CfaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up CFA binary sensors from a config entry."""
    coordinator = entry.runtime_data.coordinator
    slug = entry.runtime_data.district_slug
    entities: list[BinarySensorEntity] = []
    for day in _DAYS:
        entities.append(CfaTotalFireBanBinarySensor(coordinator, slug, day))
        entities.append(CfaElevatedDangerBinarySensor(coordinator, slug, day))
    async_add_entities(entities)


class _CfaDayBinarySensor(CfaEntity, BinarySensorEntity):
    """A forecast-day binary sensor."""

    # No device class: an outside-world event, not a fault or safety sensor of
    # this home, so HA's Maintenance/Security summaries don't count it.
    _attr_device_class = None

    def __init__(
        self, coordinator: CfaFireForecastCoordinator, district_slug: str, day_index: int
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug)
        self._day_index = day_index

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Attributes."""
        day = self._day(self._day_index) or {}
        return {
            "district": self._district_name,
            "date": day.get("date_label"),
            "forecast_date": day.get("date"),
            "fire_danger_rating": day.get("rating"),
            "total_fire_ban": day.get("total_fire_ban"),
            "district_url": district_url(self._district_slug),
        } | self._freshness_attrs()


class CfaTotalFireBanBinarySensor(_CfaDayBinarySensor):
    """On when a Total Fire Ban applies to the district (incl. statewide)."""
    # A Total Fire Ban is a safety matter for the household: show it under Security.
    _attr_device_class = BinarySensorDeviceClass.SAFETY

    def __init__(
        self, coordinator: CfaFireForecastCoordinator, district_slug: str, day_index: int
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug, day_index)
        self._attr_unique_id = f"cfa_{district_slug}_tfb_active_{DAY_LABELS[day_index]}"
        self._attr_name = f"Total Fire Ban {DAY_FRIENDLY[day_index]}"

    @property
    def is_on(self) -> bool | None:
        """True on a day of Total Fire Ban."""
        day = self._day(self._day_index)
        return None if day is None else bool(day.get("total_fire_ban"))

    @property
    def icon(self) -> str:
        """Icon."""
        return "mdi:fire-alert" if self.is_on else "mdi:fire-off"


class CfaElevatedDangerBinarySensor(_CfaDayBinarySensor):
    """On when fire danger is Extreme or Catastrophic."""

    def __init__(
        self, coordinator: CfaFireForecastCoordinator, district_slug: str, day_index: int
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug, day_index)
        self._attr_unique_id = f"cfa_{district_slug}_elevated_{DAY_LABELS[day_index]}"
        self._attr_name = f"Elevated Fire Danger {DAY_FRIENDLY[day_index]}"

    @property
    def is_on(self) -> bool | None:
        """True for an Extreme or Catastrophic rating."""
        day = self._day(self._day_index)
        return None if day is None else day.get("rating") in ELEVATED_RATINGS

    @property
    def icon(self) -> str:
        """Icon."""
        return "mdi:alert-octagon" if self.is_on else "mdi:shield-check"
