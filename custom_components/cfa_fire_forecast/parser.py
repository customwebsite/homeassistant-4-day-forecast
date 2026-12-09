"""Feed parsing for the CFA Fire Forecast integration.

Pure functions with no Home Assistant imports, so they can be tested
offline against saved feed samples.

Two sources are understood:

* CFA RSS feeds (combined all-district feed, or one feed per district).
* The VicEmergency GeoJSON feed, whose ``properties.conditions`` block has
  per-district fire danger ratings, Total Fire Ban status, Heat Health Alerts
  and thunderstorm asthma forecasts.

Every forecast day is tagged with its calendar date (Victorian time) so that
entities can line days up with *today* when they are read, even if the data
was fetched before midnight and a poll has been missed since.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Any
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from .const import (
    AUTO_DETECT_MAX_KM,
    DISTRICT_FEED_NAMES,
    DISTRICT_POINTS,
    DISTRICTS,
    ELEVATED_ASTHMA_LEVELS,
    RATING_SEVERITY,
    TIMEZONE,
)

TZ = ZoneInfo(TIMEZONE)

KNOWN_RATINGS = tuple(RATING_SEVERITY)

# Feed district name (upper case) -> slug. Accepts "&" as well as "and".
_NAME_TO_SLUG: dict[str, str] = {}
for _slug, _name in DISTRICT_FEED_NAMES.items():
    _NAME_TO_SLUG[_name.upper()] = _slug
    _NAME_TO_SLUG[DISTRICTS[_slug].upper()] = _slug

# Longest names first so "North Central" wins over "Central" in alternations.
_NAMES_ALT = "|".join(
    re.escape(n) for n in sorted(_NAME_TO_SLUG, key=len, reverse=True)
)

# ---------------------------------------------------------------------------
# Regex patterns for the HTML description in CFA RSS items
# ---------------------------------------------------------------------------

# "Central: MODERATE" (ratings section)
RE_RATING = re.compile(
    r"(?<![\w-])(" + _NAMES_ALT + r"):\s*"
    r"(NO RATING|LOW-MODERATE|MODERATE|HIGH|EXTREME|CATASTROPHIC)\b",
    re.IGNORECASE,
)
# "Central: NO - RESTRICTIONS MAY APPLY" / "Mallee: YES - TOTAL FIRE BAN IN FORCE"
# (TFB section of the combined feed, one line per district)
RE_TFB_LINE = re.compile(
    r"(?<![\w-])(" + _NAMES_ALT + r"):\s*(YES|NO)\b",
    re.IGNORECASE,
)
RE_TFB_NO = re.compile(
    r"is\s+not\s+currently\s+a\s+day\s+of\s+Total\s+Fire\s+Ban",
    re.IGNORECASE,
)
RE_TFB_DECLARED = re.compile(
    r"(?:has\s+been\s+)?declared\s+a\s+day\s+of\s+Total\s+Fire\s+Ban",
    re.IGNORECASE,
)
RE_TFB_IS = re.compile(
    r"is\s+(?:currently\s+)?a\s+day\s+of\s+Total\s+Fire\s+Ban",
    re.IGNORECASE,
)
RE_TFB_STATEWIDE = re.compile(
    r"(?:whole\s+(?:of\s+the\s+)?State\s+of\s+Victoria|statewide|state-wide)",
    re.IGNORECASE,
)
RE_TFB_DISTRICT_LIST = re.compile(
    r"Total\s+Fire\s+Ban\s+(?:in\s+the\s+|for\s+the\s+)(.*?)(?:district\(?s?\)?|$)",
    re.IGNORECASE | re.DOTALL,
)
RE_ISSUED_AT = re.compile(
    r"Bureau\s+of\s+Meteorology\s+forecast\s+issued\s+at:\s*"
    r"(.+?\d{1,2}:\d{2}\s*(?:AM|PM)?)",
    re.IGNORECASE,
)
RE_FORECAST_TITLE = re.compile(
    r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Today|Tomorrow)",
    re.IGNORECASE,
)
RE_TITLE_DATE = re.compile(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})")


def _district_pattern(district_name: str) -> re.Pattern[str]:
    """Match a district name in a TFB declaration list.

    "Central" must not match inside "North Central", and no name may match
    in the middle of a word.
    """
    escaped = re.escape(district_name).replace(r"\ and\ ", r"\s+(?:and|&)\s+")
    if district_name == "Central":
        return re.compile(r"(?<!North )(?<!\w)" + escaped, re.IGNORECASE)
    return re.compile(r"(?<!\w)" + escaped, re.IGNORECASE)


def strip_html(text: str) -> str:
    """Remove HTML tags and decode entities."""
    text = unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalise_rating(value: Any) -> str:
    """Return a known AFDRS rating, "NO RATING" for blanks, else "UNKNOWN"."""
    text = str(value or "").strip().upper().replace("–", "-")
    if not text or text in ("NONE", "N/A", "NIL"):
        return "NO RATING"
    text = re.sub(r"\s*-\s*", "-", text)
    if text in KNOWN_RATINGS:
        return text
    if text in ("NO-RATING", "NORATING"):
        return "NO RATING"
    return "UNKNOWN"


def severity(rating: str) -> int:
    """Return the numeric severity of a rating (0 for no/unknown rating)."""
    return RATING_SEVERITY.get(rating, 0)


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------


def today_local(now: datetime | None = None) -> date:
    """Return today's date in Victoria."""
    return (now or datetime.now(TZ)).astimezone(TZ).date()


def parse_title_date(title: str) -> date | None:
    """Parse an RSS item title like "Wednesday, 09 December 2026"."""
    m = RE_TITLE_DATE.search(title or "")
    if not m:
        return None
    try:
        return datetime.strptime(
            f"{m.group(1)} {m.group(2)[:3].title()} {m.group(3)}", "%d %b %Y"
        ).date()
    except ValueError:
        return None


def parse_iso_local_date(value: Any) -> date | None:
    """Convert an ISO timestamp (e.g. "2026-12-08T13:00:00.000Z") to a local date."""
    dt = parse_iso_datetime(value)
    return dt.astimezone(TZ).date() if dt else None


def parse_iso_datetime(value: Any) -> datetime | None:
    """Parse an ISO 8601 timestamp; naive values are taken as UTC."""
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    return dt


def parse_pub_date(value: Any) -> datetime | None:
    """Parse a feed publication time: RFC 2822 (CFA pubDate) or ISO (VicEmergency)."""
    if not value or not isinstance(value, str):
        return None
    dt = parse_iso_datetime(value)
    if dt is not None:
        return dt
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    return dt


def date_label(day: date) -> str:
    """Format a date like the CFA RSS titles: "Wednesday, 09 December 2026"."""
    return day.strftime("%A, %d %B %Y")


def align_days(
    days: list[dict[str, Any]], today: date, count: int = 4
) -> list[dict[str, Any] | None]:
    """Line forecast days up with today, today+1, ... today+count-1.

    Days in the past are dropped (e.g. data fetched yesterday and not
    refreshed since midnight). A slot with no forecast is None. Days with no
    parseable date fall back to their position in the feed.
    """
    slots: list[dict[str, Any] | None] = [None] * count
    for pos, day in enumerate(days):
        iso = day.get("date")
        if iso:
            try:
                offset = (date.fromisoformat(iso) - today).days
            except ValueError:
                offset = pos
        else:
            offset = pos
        if 0 <= offset < count and slots[offset] is None:
            slots[offset] = day
    return slots


# ---------------------------------------------------------------------------
# CFA RSS
# ---------------------------------------------------------------------------


def parse_rss_xml(raw: bytes | str) -> tuple[str | None, list[tuple[str, str]]]:
    """Parse RSS into (channel pubDate, [(title, description_html), ...]).

    Non-forecast items such as "Fire restrictions by municipality" are skipped.
    """
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    raw = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
    root = ElementTree.fromstring(raw)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Invalid RSS structure - no <channel> element")

    pub_date = None
    pub_el = channel.find("pubDate")
    if pub_el is not None and pub_el.text:
        pub_date = pub_el.text.strip()

    items: list[tuple[str, str]] = []
    for item in channel.findall("item"):
        title_el = item.find("title")
        desc_el = item.find("description")
        if title_el is None or desc_el is None:
            continue
        title = (title_el.text or "").strip()
        if not RE_FORECAST_TITLE.match(title):
            continue
        items.append((title, desc_el.text or ""))
    return pub_date, items


def parse_cfa_item(description_html: str, district_name: str) -> dict[str, Any]:
    """Parse one RSS item description for one district.

    Works for the combined feed (all districts listed) and the per-district
    feed (one district). Only lines naming *district_name* are used; if the
    district is not found the rating is "UNKNOWN" (never another district's).
    """
    text = strip_html(description_html)
    wanted = _NAME_TO_SLUG.get(district_name.upper())

    rating = "UNKNOWN"
    for m in RE_RATING.finditer(text):
        if _NAME_TO_SLUG.get(m.group(1).upper()) == wanted:
            rating = m.group(2).upper()
            break

    # -- Total Fire Ban --
    # 1. Combined feed: explicit per-district line "District: YES/NO - ...".
    # 2. Otherwise the declaration sentence, which names the districts.
    tfb: bool | None = None
    for m in RE_TFB_LINE.finditer(text):
        if _NAME_TO_SLUG.get(m.group(1).upper()) == wanted:
            tfb = m.group(2).upper() == "YES"
            break
    if tfb is None:
        if RE_TFB_NO.search(text):
            tfb = False
        elif RE_TFB_DECLARED.search(text) or RE_TFB_IS.search(text):
            if RE_TFB_STATEWIDE.search(text):
                tfb = True
            else:
                m = RE_TFB_DISTRICT_LIST.search(text)
                if m:
                    tfb = bool(_district_pattern(district_name).search(m.group(1)))
                else:
                    # Declared but the district list can't be read: assume it
                    # applies (a false alarm beats a missed ban).
                    tfb = True
        else:
            tfb = False

    issued_at = None
    m = RE_ISSUED_AT.search(text)
    if m:
        issued_at = m.group(1).strip()

    return {
        "rating": rating,
        "severity": severity(rating),
        "total_fire_ban": tfb,
        "issued_at": issued_at,
    }


def _cfa_days(
    items: list[tuple[str, str]], feed_name: str
) -> list[dict[str, Any]]:
    days = []
    for title, desc in items:
        parsed = parse_cfa_item(desc, feed_name)
        day = parse_title_date(title)
        parsed["date"] = day.isoformat() if day else None
        parsed["date_label"] = title
        days.append(parsed)
    return days


def parse_cfa_combined(raw: bytes | str) -> dict[str, dict[str, Any]]:
    """Parse the combined CFA feed for all nine districts.

    Returns {slug: {"pub_date", "forecasts": [...]}}. Raises ValueError when
    the feed has no forecast items or no district has a recognisable rating.
    """
    pub_date, items = parse_rss_xml(raw)
    if not items:
        raise ValueError("Combined feed has no forecast items")
    result = {
        slug: {"pub_date": pub_date, "forecasts": _cfa_days(items, name)}
        for slug, name in DISTRICT_FEED_NAMES.items()
    }
    if all(
        f["rating"] == "UNKNOWN" for d in result.values() for f in d["forecasts"]
    ):
        raise ValueError(
            "Combined feed has no recognisable ratings - format may have changed"
        )
    return result


def parse_cfa_district(raw: bytes | str, slug: str) -> dict[str, Any]:
    """Parse a per-district CFA feed. Returns {"pub_date", "forecasts"}."""
    pub_date, items = parse_rss_xml(raw)
    if not items:
        raise ValueError(f"District feed for {slug} has no forecast items")
    return {
        "pub_date": pub_date,
        "forecasts": _cfa_days(items, DISTRICT_FEED_NAMES[slug]),
    }


# ---------------------------------------------------------------------------
# VicEmergency conditions
# ---------------------------------------------------------------------------


def normalise_heat(value: Any) -> str:
    """Heat Health Alert text, or "none" when not declared."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not text or re.search(r"not declared|^none$|^nil$|^no$", text, re.IGNORECASE):
        return "none"
    return text


def normalise_asthma(value: Any) -> str | None:
    """Thunderstorm asthma level in lower case ("none", "low", "moderate", ...).

    None when the feed has no forecast for that day.
    """
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip().lower()
    if not text or text in ("nil", "not forecast", "n/a"):
        return "none"
    return text


def asthma_elevated(level: str | None) -> bool:
    """True for a moderate or high thunderstorm asthma forecast."""
    return bool(level) and any(lvl in level for lvl in ELEVATED_ASTHMA_LEVELS)


def _lookup(block: Any, slug: str) -> Any:
    """Value for a district from a {district name: value} block."""
    if not isinstance(block, dict):
        return None
    for name, value in block.items():
        if _NAME_TO_SLUG.get(str(name).strip().upper()) == slug:
            return value
    return None


def parse_vicemergency(raw: bytes | str | dict[str, Any]) -> dict[str, Any]:
    """Parse the conditions block of the VicEmergency GeoJSON feed.

    Returns {"updated": ISO str | None, "districts": {slug: {"forecasts":
    [{date, date_label, rating, severity, total_fire_ban, heat, asthma}]}}}.
    The undated top-level block is today's conditions (dated by the feed's
    lastUpdated) and is used only when no dated forecast covers that day.
    Raises ValueError when there is no conditions block.
    """
    data = json.loads(raw) if isinstance(raw, (bytes, str)) else raw
    props = (data or {}).get("properties") or {}
    cond = props.get("conditions")
    if not isinstance(cond, dict):
        raise ValueError("VicEmergency feed has no conditions block")

    updated = props.get("lastUpdated")
    updated_dt = parse_iso_datetime(updated)
    feed_today = today_local(updated_dt) if updated_dt else today_local()

    blocks: list[tuple[date | None, dict[str, Any]]] = []
    dated: set[date] = set()
    for fc in cond.get("forecasts") or []:
        if isinstance(fc, dict):
            day = parse_iso_local_date(fc.get("date"))
            blocks.append((day, fc))
            if day:
                dated.add(day)
    if feed_today not in dated:
        blocks.insert(0, (feed_today, cond))
    blocks.sort(key=lambda b: b[0] or date.max)

    districts: dict[str, dict[str, Any]] = {}
    for slug in DISTRICT_FEED_NAMES:
        days = []
        for day, block in blocks:
            fdr = block.get("fdr")
            raw_rating = _lookup(fdr, slug)
            rating = "UNKNOWN" if raw_rating is None else normalise_rating(raw_rating)
            tfb_raw = _lookup(block.get("tfb"), slug)
            heat_raw = _lookup(block.get("heat"), slug)
            asthma_raw = _lookup(block.get("asthma"), slug)
            days.append(
                {
                    "date": day.isoformat() if day else None,
                    "date_label": date_label(day) if day else None,
                    "rating": rating,
                    "severity": severity(rating),
                    "total_fire_ban": bool(
                        re.match(r"\s*YES", str(tfb_raw or ""), re.IGNORECASE)
                    ),
                    "tfb_text": tfb_raw,
                    "heat": None if heat_raw is None else normalise_heat(heat_raw),
                    "asthma": normalise_asthma(asthma_raw),
                }
            )
        districts[slug] = {"forecasts": days}

    return {"updated": updated, "districts": districts}


def has_fire_ratings(vic: dict[str, Any]) -> bool:
    """True if parsed VicEmergency data has at least one usable rating."""
    return any(
        f["rating"] != "UNKNOWN"
        for d in vic.get("districts", {}).values()
        for f in d["forecasts"]
    )


# ---------------------------------------------------------------------------
# District auto-detection
# ---------------------------------------------------------------------------


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_district(
    lat: float | None, lon: float | None, max_km: float = AUTO_DETECT_MAX_KM
) -> str | None:
    """Fire weather district slug nearest to a location, or None if too far.

    Uses the nearest council town of each district; near a district boundary
    the result may be the neighbouring district, so it is only a default.
    """
    if lat is None or lon is None:
        return None
    best: tuple[float, str] | None = None
    for slug, points in DISTRICT_POINTS.items():
        for plat, plon in points:
            d = haversine_km(lat, lon, plat, plon)
            if best is None or d < best[0]:
                best = (d, slug)
    return best[1] if best and best[0] <= max_km else None

