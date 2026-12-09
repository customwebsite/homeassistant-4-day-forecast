"""Data coordinator for the CFA Fire Forecast integration.

Fetches fire danger ratings and Total Fire Ban status, plus Heat Health
Alerts and thunderstorm asthma forecasts.

Fire danger / Total Fire Ban, in order of preference:
  1. CFA combined RSS feed (all districts, 1 HTTP request)
  2. VicEmergency GeoJSON feed conditions block (fetched anyway for heat
     and asthma, on a different host - so it is a real fallback)
  3. CFA per-district RSS feeds (1 request per tracked district)
After repeated combined-feed failures the combined feed is only retried
every few cycles (saves the timeout delay).

Heat Health Alerts and thunderstorm asthma come only from VicEmergency.

Resilience: each district keeps its last good data, with the time it was
fetched. A failed poll never clears data; entities stay available (and
report themselves stale) until the data is older than MAX_DATA_AGE_HOURS.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CFA_COMBINED_RSS_URL,
    CFA_RSS_URL,
    DEFAULT_SCAN_INTERVAL,
    DISTRICTS,
    DOMAIN,
    MAX_DATA_AGE_HOURS,
    STALE_MINUTES,
    VICEMERGENCY_URL,
)
from .parser import (
    has_fire_ratings,
    parse_cfa_combined,
    parse_cfa_district,
    parse_iso_datetime,
    parse_pub_date,
    parse_vicemergency,
)

_LOGGER = logging.getLogger(__name__)

# After this many consecutive combined-feed failures, skip straight to the
# fallbacks for a while (saves the timeout delay each cycle).
_COMBINED_FAIL_THRESHOLD = 3
# Re-try the combined feed every N cycles even while in fallback mode.
_COMBINED_RETRY_INTERVAL = 10

_TIMEOUT = aiohttp.ClientTimeout(total=30)

type DistrictData = dict[str, Any]


async def _get(session: aiohttp.ClientSession, url: str) -> bytes:
    """GET a URL and return the body; raise UpdateFailed on HTTP errors."""
    async with session.get(url, timeout=_TIMEOUT) as resp:
        if resp.status != 200:
            raise UpdateFailed(f"{url} returned HTTP {resp.status}")
        return await resp.read()


class CfaFireForecastCoordinator(DataUpdateCoordinator[dict[str, DistrictData]]):
    """Shared coordinator for all configured districts.

    A single instance serves every config entry; each entry registers its
    district slug. ``data`` is {slug: district data}.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        scan_interval: int = DEFAULT_SCAN_INTERVAL,
    ) -> None:
        """Initialise the coordinator."""
        self._district_slugs: set[str] = set()
        self._combined_fail_count = 0
        self._cycle_count = 0
        self._last_source = "none"
        self._last_error: str | None = None
        self._failed_districts: list[str] = []
        self._fallback_active = False
        self._consecutive_failures = 0
        self._vic_error: str | None = None
        self._vic_updated: str | None = None
        self._vic_fetched_at: datetime | None = None

        super().__init__(
            hass,
            _LOGGER,
            # Shared by several config entries, so not tied to one of them.
            config_entry=None,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )

    # -- District tracking --------------------------------------------------

    def add_district(self, slug: str) -> None:
        """Register a district to be parsed on each update."""
        self._district_slugs.add(slug)

    def remove_district(self, slug: str) -> None:
        """Unregister a district."""
        self._district_slugs.discard(slug)

    @property
    def tracked_districts(self) -> set[str]:
        """Return the set of currently tracked district slugs."""
        return set(self._district_slugs)

    # -- Health information -------------------------------------------------

    @property
    def last_source(self) -> str:
        """Which feed supplied fire danger data on the last successful poll."""
        return self._last_source

    @property
    def last_error(self) -> str | None:
        """Last error message, if any."""
        return self._last_error

    @property
    def combined_fail_count(self) -> int:
        """Consecutive combined-feed failure count."""
        return self._combined_fail_count

    @property
    def fallback_active(self) -> bool:
        """Whether the combined feed is being skipped after repeated failures."""
        return self._fallback_active

    @property
    def failed_districts(self) -> list[str]:
        """Districts that failed on the last individual-feed fetch."""
        return list(self._failed_districts)

    @property
    def consecutive_failures(self) -> int:
        """Polls in a row that produced no new fire danger data."""
        return self._consecutive_failures

    @property
    def vicemergency_error(self) -> str | None:
        """Last VicEmergency feed error (heat/asthma source), if any."""
        return self._vic_error

    @property
    def vicemergency_updated(self) -> str | None:
        """VicEmergency feed's own lastUpdated timestamp (ISO)."""
        return self._vic_updated

    @property
    def vicemergency_feed_stale(self) -> bool:
        """True when VicEmergency's lastUpdated is older than expected."""
        published = parse_iso_datetime(self._vic_updated)
        if published is None or self._vic_fetched_at is None:
            return False
        return self._vic_fetched_at - published > timedelta(minutes=STALE_MINUTES)

    @staticmethod
    def is_stale(published: Any, fetched_at: datetime | None, now: datetime) -> bool:
        """Widget rule: stale when the source published over 30 minutes ago.

        *published* is the feed's own time (CFA pubDate or VicEmergency
        lastUpdated); the fetch time is used when the feed has none.
        """
        ref = parse_pub_date(published) or fetched_at
        return ref is None or now - ref > timedelta(minutes=STALE_MINUTES)

    @staticmethod
    def max_data_age() -> timedelta:
        """Age after which data is too old to show (entities unavailable)."""
        return timedelta(hours=MAX_DATA_AGE_HOURS)

    # -- Update interval management -----------------------------------------

    def update_interval_seconds(self, seconds: int) -> None:
        """Change the polling interval (takes effect on next cycle)."""
        self.update_interval = timedelta(seconds=seconds)

    # -- Fetching -----------------------------------------------------------

    async def _fetch_combined(self, session: aiohttp.ClientSession) -> dict[str, Any]:
        raw = await _get(session, CFA_COMBINED_RSS_URL)
        try:
            return parse_cfa_combined(raw)
        except (ValueError, SyntaxError) as err:  # ParseError is a SyntaxError
            raise UpdateFailed(f"Combined feed: {err}") from err

    async def _fetch_vicemergency(
        self, session: aiohttp.ClientSession
    ) -> dict[str, Any]:
        raw = await _get(session, VICEMERGENCY_URL)
        try:
            return parse_vicemergency(raw)
        except ValueError as err:  # includes JSONDecodeError
            raise UpdateFailed(f"VicEmergency feed: {err}") from err

    async def _fetch_individual(
        self, session: aiohttp.ClientSession, slugs: set[str]
    ) -> tuple[dict[str, Any], list[str]]:
        async def one(slug: str) -> dict[str, Any]:
            raw = await _get(session, CFA_RSS_URL.format(slug=slug.replace("-", "")))
            try:
                return parse_cfa_district(raw, slug)
            except (ValueError, SyntaxError) as err:
                raise UpdateFailed(f"{slug} feed: {err}") from err

        ordered = sorted(slugs)
        results = await asyncio.gather(
            *(one(s) for s in ordered), return_exceptions=True
        )
        ok: dict[str, Any] = {}
        failed: list[str] = []
        for slug, res in zip(ordered, results, strict=True):
            if isinstance(res, BaseException):
                if not isinstance(res, Exception):
                    raise res
                _LOGGER.debug("Individual feed failed for %s: %s", slug, res)
                failed.append(slug)
            else:
                ok[slug] = res
        return ok, failed

    def _use_combined_this_cycle(self) -> bool:
        if self._combined_fail_count < _COMBINED_FAIL_THRESHOLD:
            self._fallback_active = False
            return True
        self._fallback_active = True
        return self._cycle_count % _COMBINED_RETRY_INTERVAL == 0

    async def _async_update_data(self) -> dict[str, DistrictData]:
        """Fetch all sources and merge them with the last good data."""
        previous: dict[str, DistrictData] = dict(self.data or {})
        slugs = set(self._district_slugs)
        if not slugs:
            return previous

        self._cycle_count += 1
        session = async_get_clientsession(self.hass)
        now = dt_util.utcnow()
        errors: list[str] = []

        try_combined = self._use_combined_this_cycle()
        combined_coro = self._fetch_combined(session) if try_combined else None
        vic_coro = self._fetch_vicemergency(session)
        if combined_coro is not None:
            combined_res, vic_res = await asyncio.gather(
                combined_coro, vic_coro, return_exceptions=True
            )
        else:
            combined_res = None
            (vic_res,) = await asyncio.gather(vic_coro, return_exceptions=True)
        for res in (combined_res, vic_res):
            if isinstance(res, BaseException) and not isinstance(res, Exception):
                raise res

        # -- VicEmergency (heat/asthma, and fire fallback) --
        vic: dict[str, Any] | None = None
        if isinstance(vic_res, Exception):
            self._vic_error = str(vic_res) or type(vic_res).__name__
            _LOGGER.debug("VicEmergency feed failed: %s", self._vic_error)
        else:
            vic = vic_res
            self._vic_error = None
            self._vic_updated = vic.get("updated")
            self._vic_fetched_at = now

        # -- Fire danger: combined -> VicEmergency -> individual --
        fire: dict[str, Any] = {}
        source = "none"
        self._failed_districts = []
        if try_combined:
            if isinstance(combined_res, Exception):
                self._combined_fail_count += 1
                msg = str(combined_res) or type(combined_res).__name__
                errors.append(f"combined: {msg}")
                log = (
                    _LOGGER.warning
                    if self._combined_fail_count == _COMBINED_FAIL_THRESHOLD
                    else _LOGGER.debug
                )
                log(
                    "CFA combined feed failed %d time(s) in a row: %s",
                    self._combined_fail_count,
                    msg,
                )
            else:
                if self._combined_fail_count >= _COMBINED_FAIL_THRESHOLD:
                    _LOGGER.info(
                        "CFA combined feed recovered after %d failures",
                        self._combined_fail_count,
                    )
                self._combined_fail_count = 0
                self._fallback_active = False
                fire = {s: combined_res[s] for s in slugs if s in combined_res}
                source = "combined"

        if not fire and vic is not None and has_fire_ratings(vic):
            fire = {
                s: {"pub_date": vic.get("updated"), "forecasts": vic["districts"][s]["forecasts"]}
                for s in slugs
                if s in vic["districts"]
            }
            source = "vicemergency"
        elif not fire and vic is not None:
            errors.append("vicemergency: no fire danger ratings in feed")
        elif not fire and self._vic_error:
            errors.append(f"vicemergency: {self._vic_error}")

        if not fire:
            ok, failed = await self._fetch_individual(session, slugs)
            fire = ok
            self._failed_districts = failed
            if ok:
                source = "individual"
            if failed:
                errors.append(f"individual feeds failed for: {', '.join(failed)}")

        # -- Merge with last good data --
        result: dict[str, DistrictData] = {}
        for slug in slugs:
            old = previous.get(slug)
            if slug in fire:
                entry: DistrictData = {
                    "district_slug": slug,
                    "district_name": DISTRICTS.get(slug, slug),
                    "source": source,
                    "pub_date": fire[slug].get("pub_date"),
                    "forecasts": fire[slug]["forecasts"],
                    "fetched_at": now,
                }
            elif old is not None:
                entry = dict(old)
            else:
                continue

            if vic is not None and slug in vic["districts"]:
                entry["health"] = {
                    "forecasts": [
                        {"date": f["date"], "heat": f["heat"], "asthma": f["asthma"]}
                        for f in vic["districts"][slug]["forecasts"]
                    ],
                    "updated": vic.get("updated"),
                    "fetched_at": now,
                }
            elif old is not None and old.get("health"):
                entry["health"] = old["health"]
            else:
                entry.setdefault("health", None)
            result[slug] = entry

        self._last_error = "; ".join(errors) or None
        if fire:
            self._last_source = source
            self._consecutive_failures = 0
            return result

        # Nothing new for fire danger. HA keeps self.data (the last good
        # data) on UpdateFailed and logs the outage once; entities stay
        # available until the data is older than MAX_DATA_AGE_HOURS. Keep any
        # fresh heat/asthma data we did get.
        self._consecutive_failures += 1
        if result and vic is not None:
            self.data = result
        raise UpdateFailed(
            "No fire danger data from any CFA or VicEmergency feed "
            f"({self._last_error})"
        )
