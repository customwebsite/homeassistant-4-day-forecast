"""Sensor platform for the CFA Fire Forecast integration."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import CfaConfigEntry
from .const import (
    CONF_FORECAST_DAYS,
    DEFAULT_FORECAST_DAYS,
    DOMAIN,
    ELEVATED_RATINGS,
    RATING_COLOURS,
    RATING_ICONS,
)
from .coordinator import CfaFireForecastCoordinator
from .entity import DAY_FRIENDLY, DAY_LABELS, CfaEntity, district_url
from .parser import align_days, asthma_elevated, today_local

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CfaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up CFA Fire Forecast sensors from a config entry."""
    coordinator = entry.runtime_data.coordinator
    slug = entry.runtime_data.district_slug
    forecast_days: int = entry.options.get(CONF_FORECAST_DAYS, DEFAULT_FORECAST_DAYS)

    entities: list[SensorEntity] = []
    for day_index in range(forecast_days):
        entities.append(CfaFireDangerRatingSensor(coordinator, slug, day_index))
        entities.append(CfaTotalFireBanSensor(coordinator, slug, day_index))
    entities.append(CfaMaxSeveritySensor(coordinator, slug))
    entities.append(CfaHeatHealthSensor(coordinator, slug))
    entities.append(CfaThunderstormAsthmaSensor(coordinator, slug))
    entities.append(CfaFeedStatusSensor(coordinator, slug))

    # Remove sensors of this entry that no longer exist (e.g. fewer forecast
    # days configured). Only the sensor domain: binary sensors are managed by
    # their own platform.
    valid = {e.unique_id for e in entities}
    ent_reg = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if reg_entry.domain == "sensor" and reg_entry.unique_id not in valid:
            _LOGGER.info("Removing stale CFA sensor %s", reg_entry.entity_id)
            ent_reg.async_remove(reg_entry.entity_id)

    async_add_entities(entities)


class CfaFireDangerRatingSensor(CfaEntity, SensorEntity):
    """Fire danger rating for one forecast day."""

    def __init__(
        self, coordinator: CfaFireForecastCoordinator, district_slug: str, day_index: int
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug)
        self._day_index = day_index
        self._attr_unique_id = f"cfa_{district_slug}_rating_{DAY_LABELS[day_index]}"
        self._attr_name = f"Fire Danger Rating {DAY_FRIENDLY[day_index]}"

    @property
    def native_value(self) -> str | None:
        """Rating, e.g. MODERATE; unknown if the feed has no forecast for the day."""
        day = self._day(self._day_index)
        return day.get("rating", "UNKNOWN") if day else None

    @property
    def icon(self) -> str:
        """Icon by rating."""
        return RATING_ICONS.get(str(self.native_value or ""), "mdi:fire-alert")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Attributes."""
        attrs: dict[str, Any] = {"district_url": district_url(self._district_slug)}
        day = self._day(self._day_index)
        district = self._district_data() or {}
        if day:
            rating = day.get("rating", "UNKNOWN")
            attrs |= {
                "date": day.get("date_label"),
                "forecast_date": day.get("date"),
                "severity": day.get("severity", 0),
                "colour": RATING_COLOURS.get(rating, "#808080"),
                "total_fire_ban": day.get("total_fire_ban", False),
                "elevated": rating in ELEVATED_RATINGS,
            }
            if day.get("issued_at"):
                attrs["forecast_issued_at"] = day["issued_at"]
        if district.get("pub_date"):
            attrs["feed_published"] = district["pub_date"]
        attrs["feed_source"] = district.get("source")
        return attrs | self._freshness_attrs()


class CfaTotalFireBanSensor(CfaEntity, SensorEntity):
    """Total Fire Ban for one forecast day ("Yes"/"No").

    Kept for backwards compatibility; the binary sensors are nicer for
    automations.
    """

    def __init__(
        self, coordinator: CfaFireForecastCoordinator, district_slug: str, day_index: int
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug)
        self._day_index = day_index
        self._attr_unique_id = f"cfa_{district_slug}_tfb_{DAY_LABELS[day_index]}"
        self._attr_name = f"Total Fire Ban {DAY_FRIENDLY[day_index]}"

    @property
    def native_value(self) -> str | None:
        """Yes or No."""
        day = self._day(self._day_index)
        if day is None:
            return None
        return "Yes" if day.get("total_fire_ban") else "No"

    @property
    def icon(self) -> str:
        """Icon by TFB status."""
        return "mdi:fire-alert" if self.native_value == "Yes" else "mdi:fire-off"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Attributes."""
        day = self._day(self._day_index)
        if day is None:
            return self._freshness_attrs()
        return {
            "date": day.get("date_label"),
            "forecast_date": day.get("date"),
            "fire_danger_rating": day.get("rating", "UNKNOWN"),
        } | self._freshness_attrs()


class CfaMaxSeveritySensor(CfaEntity, SensorEntity):
    """Highest fire danger rating over the forecast days."""

    _attr_icon = "mdi:fire"

    def __init__(self, coordinator: CfaFireForecastCoordinator, district_slug: str) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug)
        self._attr_unique_id = f"cfa_{district_slug}_max_severity"
        self._attr_name = "Max Fire Danger Rating"

    def _present(self) -> list[dict[str, Any]]:
        return [d for d in self._days() if d]

    def _worst(self) -> dict[str, Any] | None:
        days = self._present()
        return max(days, key=lambda f: f.get("severity", 0)) if days else None

    @property
    def native_value(self) -> str | None:
        """Worst rating."""
        worst = self._worst()
        return worst.get("rating", "UNKNOWN") if worst else None

    @property
    def icon(self) -> str:
        """Icon by rating."""
        return RATING_ICONS.get(str(self.native_value or ""), "mdi:fire")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Attributes."""
        worst = self._worst()
        if worst is None:
            return self._freshness_attrs()
        days = self._present()
        rating = worst.get("rating", "UNKNOWN")
        return {
            "severity": worst.get("severity", 0),
            "colour": RATING_COLOURS.get(rating, "#808080"),
            "any_total_fire_ban": any(d.get("total_fire_ban") for d in days),
            "any_elevated": any(d.get("rating") in ELEVATED_RATINGS for d in days),
            "worst_day": worst.get("date_label"),
            "worst_date": worst.get("date"),
            "forecast_days": len(days),
            "feed_source": (self._district_data() or {}).get("source"),
            "district_url": district_url(self._district_slug),
        } | self._freshness_attrs()


class _CfaHealthSensor(CfaEntity, SensorEntity):
    """Common code for the VicEmergency heat / asthma sensors."""

    _key: str

    def _health(self) -> dict[str, Any] | None:
        district = self._district_data()
        return district.get("health") if district else None

    def _health_fetched(self) -> datetime | None:
        health = self._health()
        return health.get("fetched_at") if health else None

    @property
    def available(self) -> bool:
        """Available while there is heat/asthma data within the maximum age."""
        fetched = self._health_fetched()
        return (
            fetched is not None
            and dt_util.utcnow() - fetched <= self.coordinator.max_data_age()
        )

    def _health_days(self) -> list[dict[str, Any] | None]:
        health = self._health() or {}
        return align_days(health.get("forecasts") or [], today_local(), 4)

    def _today_value(self) -> str | None:
        today = self._health_days()[0]
        return today.get(self._key) if today else None

    def _health_attrs(self) -> dict[str, Any]:
        health = self._health() or {}
        fetched = self._health_fetched()
        stale = (
            fetched is None
            or dt_util.utcnow() - fetched > self.coordinator.stale_after
            or self.coordinator.vicemergency_feed_stale
        )
        return {
            "forecast": [
                {"date": d["date"], self._key: d.get(self._key)}
                for d in self._health_days()
                if d and d.get(self._key) is not None
            ],
            "vicemergency_updated": health.get("updated"),
            "stale": stale,
            "last_successful_update": fetched.isoformat() if fetched else None,
        }


class CfaHeatHealthSensor(_CfaHealthSensor):
    """Heat Health Alert for the district today ("none" when not declared)."""

    _key = "heat"

    def __init__(self, coordinator: CfaFireForecastCoordinator, district_slug: str) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug)
        self._attr_unique_id = f"cfa_{district_slug}_heat_health_alert"
        self._attr_name = "Heat Health Alert"

    @property
    def native_value(self) -> str | None:
        """Alert text from the Department of Health, or "none"."""
        return self._today_value()

    @property
    def icon(self) -> str:
        """Icon."""
        return "mdi:thermometer-alert" if self.declared else "mdi:thermometer"

    @property
    def declared(self) -> bool:
        """True when a Heat Health Alert is declared for today."""
        value = self._today_value()
        return bool(value) and value != "none"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Attributes."""
        return {"declared": self.declared} | self._health_attrs()


class CfaThunderstormAsthmaSensor(_CfaHealthSensor):
    """Epidemic thunderstorm asthma forecast level for the district today."""

    _key = "asthma"

    def __init__(self, coordinator: CfaFireForecastCoordinator, district_slug: str) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug)
        self._attr_unique_id = f"cfa_{district_slug}_thunderstorm_asthma"
        self._attr_name = "Thunderstorm Asthma Risk"

    @property
    def native_value(self) -> str | None:
        """Level in lower case, e.g. none, low, moderate, high."""
        return self._today_value()

    @property
    def icon(self) -> str:
        """Icon."""
        return "mdi:weather-lightning-rainy" if asthma_elevated(self.native_value) else "mdi:lungs"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Attributes."""
        return {"elevated": asthma_elevated(self.native_value)} | self._health_attrs()


class CfaFeedStatusSensor(CfaEntity, SensorEntity):
    """Health of the data feeds for this district.

    ok:       fresh data from the CFA combined feed
    degraded: fresh data, but from a fallback feed (VicEmergency or the
              per-district CFA feeds), or heat/asthma data is missing
    stale:    the last polls failed; last good data is still shown
    failed:   no usable data
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: CfaFireForecastCoordinator, district_slug: str) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, district_slug)
        self._attr_unique_id = f"cfa_{district_slug}_feed_status"
        self._attr_name = "Feed Status"

    @property
    def available(self) -> bool:
        """Always available: reporting failure is its job."""
        return True

    @property
    def native_value(self) -> str:
        """ok / degraded / stale / failed."""
        district = self._district_data()
        if not district or not district.get("forecasts") or not super().available:
            return "failed"
        if self._is_stale():
            return "stale"
        if (
            district.get("source") != "combined"
            or self.coordinator.fallback_active
            or not district.get("health")
            or self.coordinator.vicemergency_error
            or self.coordinator.vicemergency_feed_stale
        ):
            return "degraded"
        return "ok"

    @property
    def icon(self) -> str:
        """Icon by state."""
        return {
            "ok": "mdi:rss",
            "degraded": "mdi:alert-circle-outline",
            "stale": "mdi:clock-alert-outline",
        }.get(self.native_value, "mdi:alert-circle")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Feed diagnostics."""
        coord = self.coordinator
        district = self._district_data() or {}
        attrs: dict[str, Any] = {
            "feed_source": district.get("source", coord.last_source),
            "combined_failures": coord.combined_fail_count,
            "fallback_active": coord.fallback_active,
            "consecutive_failures": coord.consecutive_failures,
            "vicemergency_updated": coord.vicemergency_updated,
            "vicemergency_feed_stale": coord.vicemergency_feed_stale,
            "stale_after_minutes": int(coord.stale_after.total_seconds() // 60),
        }
        if coord.failed_districts:
            attrs["failed_districts"] = coord.failed_districts
        if coord.last_error:
            attrs["last_error"] = coord.last_error
        if coord.vicemergency_error:
            attrs["vicemergency_error"] = coord.vicemergency_error
        if district.get("pub_date"):
            attrs["feed_published"] = district["pub_date"]
        return attrs | self._freshness_attrs()
