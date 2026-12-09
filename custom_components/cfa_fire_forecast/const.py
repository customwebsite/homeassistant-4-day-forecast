"""Constants for the CFA Fire Forecast integration."""

DOMAIN = "cfa_fire_forecast"
MANUFACTURER = "Country Fire Authority (CFA)"
ATTRIBUTION = "Data provided by the Country Fire Authority (CFA) Victoria, Australia"

CONF_DISTRICT = "district"
CONF_DISTRICTS = "districts"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_FORECAST_DAYS = "forecast_days"

DEFAULT_SCAN_INTERVAL = 300  # 5 minutes: must stay well under STALE_MINUTES
DEFAULT_FORECAST_DAYS = 4

# Fire weather districts and the forecasts are on Victorian local time.
TIMEZONE = "Australia/Melbourne"

# Data older than this (no successful poll) makes entities unavailable.
# Shorter outages keep the last good data and are reported as "stale".
MAX_DATA_AGE_HOURS = 24
# Data is stale when its source last published more than this long ago
# (VicEmergency widget rule: lastUpdated older than 30 minutes). Applied to
# the CFA feed's pubDate too; both feeds republish about every 10 minutes.
STALE_MINUTES = 30

# Ratings that count as "elevated" fire danger (binary sensors, alerts).
ELEVATED_RATINGS = ("EXTREME", "CATASTROPHIC")
# Thunderstorm asthma forecast levels worth acting on.
ELEVATED_ASTHMA_LEVELS = ("moderate", "high")

# Home location farther than this from every district town: no auto-detect.
AUTO_DETECT_MAX_KM = 150

# Combined CFA RSS feed containing ALL districts in one response (1 HTTP call)
CFA_COMBINED_RSS_URL = (
    "https://www.cfa.vic.gov.au/cfa/rssfeed/tfbfdrforecast_rss.xml"
)

# Per-district CFA RSS feed URL template (kept as fallback)
# Per-district feed names have no hyphens (e.g. westandsouthgippsland); the
# hyphenated slugs return 404 for six of the nine districts.
# Feed names drop the hyphens (westandsouthgippsland); coordinator strips them.
CFA_RSS_URL = "https://www.cfa.vic.gov.au/cfa/rssfeed/{slug}-firedistrict_rss.xml"

# VicEmergency public GeoJSON feed. Its properties.conditions block carries
# per-district fire danger ratings, Total Fire Ban status, Heat Health Alerts
# and epidemic thunderstorm asthma forecasts (today plus up to 4 days).
VICEMERGENCY_URL = "https://emergency.vic.gov.au/public/osom-geojson.json"

# CFA web pages (the per-district page shows the 4-day outlook)
CFA_FDR_PAGE_URL = (
    "https://www.cfa.vic.gov.au/warnings-and-restrictions/"
    "fire-bans-ratings-and-restrictions/total-fire-bans-fire-danger-ratings"
)
CFA_DISTRICT_PAGE_URL = CFA_FDR_PAGE_URL + "/{slug}-fire-district"

# Available fire districts (slug -> display name)
DISTRICTS = {
    "north-central": "North Central",
    "south-west": "South West",
    "northern-country": "Northern Country",
    "north-east": "North East",
    "central": "Central",
    "mallee": "Mallee",
    "wimmera": "Wimmera",
    "east-gippsland": "East Gippsland",
    "west-and-south-gippsland": "West & South Gippsland",
}

# Canonical district names as they appear in the CFA feed text.
# Some differ from display names (e.g. "&" vs "and").
DISTRICT_FEED_NAMES = {
    "north-central": "North Central",
    "south-west": "South West",
    "northern-country": "Northern Country",
    "north-east": "North East",
    "central": "Central",
    "mallee": "Mallee",
    "wimmera": "Wimmera",
    "east-gippsland": "East Gippsland",
    "west-and-south-gippsland": "West and South Gippsland",
}

# Fire danger ratings in ascending order of severity
FIRE_DANGER_RATINGS = [
    "NO RATING",
    "LOW-MODERATE",
    "MODERATE",
    "HIGH",
    "EXTREME",
    "CATASTROPHIC",
]

# Rating severity level (for numeric sensor / icon selection)
RATING_SEVERITY = {
    "NO RATING": 0,
    "LOW-MODERATE": 1,
    "MODERATE": 2,
    "HIGH": 3,
    "EXTREME": 4,
    "CATASTROPHIC": 5,
}

# Colours matching official AFDRS (Australian Fire Danger Rating System)
# Moderate=green, High=yellow, Extreme=orange, Catastrophic=dark red.
# LOW-MODERATE is no longer issued in Victoria but kept for older data.
RATING_COLOURS = {
    "NO RATING": "#8E8E93",  # widget's grey for unrated days
    "LOW-MODERATE": "#8DC44D",
    "MODERATE": "#64BF30",
    "HIGH": "#FFE000",
    "EXTREME": "#F78100",
    "CATASTROPHIC": "#AD0909",
}

# MDI icons per rating level for entity display
RATING_ICONS = {
    "NO RATING": "mdi:shield-check",
    "LOW-MODERATE": "mdi:fire",
    "MODERATE": "mdi:fire",
    "HIGH": "mdi:fire-alert",
    "EXTREME": "mdi:alert-octagon",
    "CATASTROPHIC": "mdi:skull-crossbones",
}


# Main towns of each council, grouped by fire weather district (from CFA's
# "Find your fire weather district" council list). Used to pick the
# district nearest to the Home Assistant home location.
DISTRICT_POINTS: dict[str, tuple[tuple[float, float], ...]] = {
    "mallee": (
        (-34.19, 142.16), (-35.07, 142.32), (-34.58, 142.77), (-35.34, 143.55),
        (-35.73, 143.92), (-35.81, 144.22), (-36.26, 143.35), (-36.37, 142.98),
        (-36.08, 143.23), (-35.50, 142.85), (-35.73, 142.37), (-35.98, 142.92),
    ),
    "wimmera": (
        (-36.71, 142.20), (-36.33, 141.65), (-36.45, 142.03), (-36.25, 142.39),
        (-37.04, 141.29), (-36.38, 141.24), (-37.06, 142.78), (-36.62, 143.26),
        (-37.14, 142.52),
    ),
    "south-west": (
        (-37.28, 142.93), (-37.43, 143.38), (-37.09, 143.47), (-38.34, 143.58),
        (-38.76, 143.67), (-38.23, 143.15), (-38.33, 143.07), (-38.34, 141.60),
        (-37.59, 141.40), (-38.13, 141.63), (-38.38, 142.24), (-38.08, 142.80),
        (-37.74, 142.02), (-37.60, 141.69), (-38.38, 142.48),
    ),
    "northern-country": (
        (-36.13, 144.75), (-36.36, 144.70), (-36.31, 145.05), (-36.76, 144.28),
        (-36.92, 144.71), (-36.38, 145.40), (-36.42, 143.61), (-36.57, 143.87),
        (-36.12, 143.72), (-35.92, 145.65), (-36.02, 146.00), (-36.09, 145.44),
        (-36.75, 145.57), (-36.79, 145.15), (-36.05, 144.11), (-36.21, 144.23),
        (-36.41, 143.97),
    ),
    "north-central": (
        (-37.05, 143.74), (-36.86, 143.73), (-37.03, 145.14), (-37.30, 144.95),
        (-37.42, 144.98), (-37.20, 145.05), (-37.06, 144.22), (-36.99, 144.26),
        (-37.19, 145.71), (-37.21, 145.43), (-37.53, 145.33), (-37.51, 145.75),
        (-37.23, 145.91), (-37.49, 145.88),
    ),
    "central": (
        (-37.81, 144.96), (-38.15, 144.36), (-37.56, 143.85), (-37.35, 144.14),
        (-37.42, 143.89), (-37.25, 144.45), (-37.49, 144.59), (-37.36, 144.53),
        (-37.68, 144.44), (-37.60, 144.23), (-38.33, 144.33), (-38.54, 143.98),
        (-37.97, 144.17), (-37.64, 143.68), (-37.68, 144.58), (-37.58, 144.73),
        (-37.60, 144.94), (-37.51, 145.12), (-37.71, 145.15), (-37.64, 145.19),
        (-37.65, 145.52), (-37.75, 145.69), (-37.76, 145.35), (-38.07, 145.49),
        (-38.20, 145.49), (-38.10, 145.28), (-38.14, 145.12), (-38.36, 144.91),
        (-38.61, 145.59), (-38.48, 145.23), (-37.90, 144.66), (-37.99, 145.21),
        (-38.27, 144.66),
    ),
    "north-east": (
        (-36.12, 146.89), (-36.36, 146.32), (-36.36, 146.69), (-36.05, 146.46),
        (-36.15, 146.61), (-36.73, 146.96), (-36.56, 146.72), (-36.74, 147.17),
        (-36.87, 147.28), (-36.98, 147.13), (-36.55, 145.98), (-37.05, 146.08),
        (-37.15, 146.44), (-37.03, 145.86), (-36.20, 147.90), (-36.22, 147.18),
        (-36.89, 147.06),
    ),
    "east-gippsland": (
        (-37.83, 147.61), (-37.88, 147.99), (-37.71, 148.46), (-37.10, 147.60),
        (-37.56, 149.75), (-37.57, 149.15), (-37.92, 147.72), (-37.26, 147.72),
    ),
    "west-and-south-gippsland": (
        (-38.16, 145.93), (-38.14, 145.86), (-37.89, 146.00), (-37.84, 146.27),
        (-38.20, 146.54), (-38.24, 146.40), (-38.18, 146.26), (-38.31, 146.42),
        (-38.48, 145.95), (-38.43, 145.82), (-38.65, 146.20), (-38.40, 146.16),
        (-38.11, 147.07), (-37.97, 146.98), (-38.56, 146.68), (-37.98, 146.79),
        (-38.15, 146.79),
    ),
}
