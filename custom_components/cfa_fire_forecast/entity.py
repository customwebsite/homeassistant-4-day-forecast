"""Base entity for the CFA Fire Forecast integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import ATTRIBUTION, CFA_DISTRICT_PAGE_URL, DISTRICTS, DOMAIN, MANUFACTURER
from .coordinator import CfaFireForecastCoordinator
from .parser import align_days, today_local

DAY_LABELS = ["today", "tomorrow", "day_3", "day_4"]
DAY_FRIENDLY = ["Today", "Tomorrow", "Day 3", "Day 4"]


def district_url(slug: str) -> str:
    """CFA page for a fire district (shows its 4-day outlook)."""
    return CFA_DISTRICT_PAGE_URL.format(slug=slug)


class CfaEntity(CoordinatorEntity[CfaFireForecastCoordinator]):
    """Common behaviour: device, last-good-data availability, day alignment."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION
    # Change on every poll; not worth recording in history.
    _unrecorded_attributes = frozenset({"data_age_minutes", "last_successful_update"})

    def __init__(self, coordinator: CfaFireForecastCoordinator, district_slug: str) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        self._district_slug = district_slug
        self._district_name = DISTRICTS.get(district_slug, district_slug)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, district_slug)},
            name=f"CFA {self._district_name} Fire District",
            manufacturer=MANUFACTURER,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=district_url(district_slug),
        )

    # -- Data access ----------------------------------------------------------

    def _district_data(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        return data.get(self._district_slug) if data else None

    def _fetched_at(self) -> datetime | None:
        district = self._district_data()
        return district.get("fetched_at") if district else None

    def _data_age_minutes(self) -> int | None:
        fetched = self._fetched_at()
        if fetched is None:
            return None
        return int((dt_util.utcnow() - fetched).total_seconds() // 60)

    def _is_stale(self) -> bool:
        district = self._district_data() or {}
        return self.coordinator.is_stale(
            district.get("pub_date"), self._fetched_at(), dt_util.utcnow()
        )

    def _days(self) -> list[dict[str, Any] | None]:
        """Forecast days aligned to [today, tomorrow, day 3, day 4]."""
        district = self._district_data()
        if not district:
            return [None] * len(DAY_LABELS)
        return align_days(district.get("forecasts") or [], today_local(), len(DAY_LABELS))

    def _day(self, index: int) -> dict[str, Any] | None:
        return self._days()[index]

    @property
    def available(self) -> bool:
        """Available while there is fire data no older than the maximum age.

        A missed poll (e.g. a saturated network link) keeps the last good
        data instead of making the entity unavailable; the stale state is
        exposed via attributes and the feed status sensor.
        """
        fetched = self._fetched_at()
        if fetched is None:
            return False
        return dt_util.utcnow() - fetched <= self.coordinator.max_data_age()

    def _freshness_attrs(self) -> dict[str, Any]:
        fetched = self._fetched_at()
        return {
            "stale": self._is_stale(),
            "data_age_minutes": self._data_age_minutes(),
            "last_successful_update": fetched.isoformat() if fetched else None,
        }
