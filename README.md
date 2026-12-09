# CFA Fire Danger Forecast for Home Assistant

[![Marketplace Validation](https://github.com/customwebsite/homeassistant-4-day-forecast/actions/workflows/marketplace-validate.yml/badge.svg)](https://github.com/customwebsite/homeassistant-4-day-forecast/actions/workflows/marketplace-validate.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A Home Assistant custom integration that provides real-time **fire danger ratings** and **Total Fire Ban** status for all CFA (Country Fire Authority) fire districts across Victoria, Australia, plus **Heat Health Alerts** and **epidemic thunderstorm asthma** forecasts for the same districts.

Fire danger data is sourced from the official [CFA RSS feeds](https://www.cfa.vic.gov.au/rss-feeds), with the [VicEmergency](https://emergency.vic.gov.au/respond/) public feed as a fallback and as the source of heat health and thunderstorm asthma information. Colours follow the AFDRS (Australian Fire Danger Rating System) standard.

---

## Features

- **4-day fire danger forecast** — Today, Tomorrow, Day 3, Day 4 (configurable 1–4 days). Days are matched by date, so after midnight "Today" really is today even if an update was missed
- **Total Fire Ban detection** — read from the per-district YES/NO line in the CFA feed, falling back to the declaration text; statewide bans supported, and "Central" is never confused with "North Central"
- **Binary sensors to automate on** — Total Fire Ban today/tomorrow and Elevated (Extreme or Catastrophic) fire danger today/tomorrow
- **Heat Health Alert and thunderstorm asthma sensors** — state `none` on ordinary days
- **District auto-detection** — the setup form pre-selects the fire weather district nearest your Home Assistant home location
- **All 9 CFA fire districts** supported, each linked to its CFA district page
- **Max Severity sensor** — highest rating across all forecast days
- **Feed Status diagnostic sensor** — `ok` / `degraded` / `stale` / `failed`
- **Three-tier feed fallback** — CFA combined feed → VicEmergency feed → CFA per-district feeds
- **Keeps last good data** — a missed update (e.g. a busy network link) does not make entities unavailable; staleness is shown in attributes and the Feed Status sensor
- **AFDRS-compliant colours** — Moderate=green, High=yellow, Extreme=orange, Catastrophic=dark red
- **Rating-specific icons** — visual differentiation per severity level
- **Lovelace card auto-registration** — card works immediately after install, no manual resource URL needed (the resource URL carries the version, so browsers pick up a new card after an upgrade)
- **Stale entity cleanup** — orphaned entities removed automatically on config changes
- **UI-based configuration** via Config Flow (no YAML required)
- **Configurable update interval** (default: 5 minutes, so data never ages past the 30-minute stale threshold between polls)

## Entities Created

For each configured district (device "CFA *District* Fire District"):

| Entity | Example Entity ID | State |
|---|---|---|
| Fire Danger Rating Today | `sensor.cfa_central_fire_district_fire_danger_rating_today` | `MODERATE` |
| Fire Danger Rating Tomorrow | `sensor.cfa_central_fire_district_fire_danger_rating_tomorrow` | `HIGH` |
| Fire Danger Rating Day 3 | `sensor.cfa_central_fire_district_fire_danger_rating_day_3` | `EXTREME` |
| Fire Danger Rating Day 4 | `sensor.cfa_central_fire_district_fire_danger_rating_day_4` | `NO RATING` |
| Total Fire Ban Today … Day 4 | `sensor.cfa_central_fire_district_total_fire_ban_today` | `Yes` / `No` |
| Max Fire Danger Rating | `sensor.cfa_central_fire_district_max_fire_danger_rating` | `EXTREME` |
| Heat Health Alert | `sensor.cfa_central_fire_district_heat_health_alert` | `none` or the alert text |
| Thunderstorm Asthma Risk | `sensor.cfa_central_fire_district_thunderstorm_asthma_risk` | `none` / `minor` / `low` / `moderate` / `high` |
| Feed Status (diagnostic) | `sensor.cfa_central_fire_district_feed_status` | `ok` / `degraded` / `stale` / `failed` |
| Total Fire Ban Today | `binary_sensor.cfa_central_fire_district_total_fire_ban_today` | `on` / `off` |
| Total Fire Ban Tomorrow | `binary_sensor.cfa_central_fire_district_total_fire_ban_tomorrow` | `on` / `off` |
| Elevated Fire Danger Today | `binary_sensor.cfa_central_fire_district_elevated_fire_danger_today` | `on` (Extreme/Catastrophic) / `off` |
| Elevated Fire Danger Tomorrow | `binary_sensor.cfa_central_fire_district_elevated_fire_danger_tomorrow` | `on` / `off` |

The number of rating and Total Fire Ban sensors depends on the **Forecast days** setting (1–4, default 4). The binary sensors (device class *safety*: `on` means unsafe) always cover today and tomorrow. A day the feed has no forecast for shows as `unknown`.

Entity IDs are derived from names, so yours may differ if you renamed the device; check **Settings → Devices & Services → CFA Fire Danger Forecast**.

### Attributes

**Fire Danger Rating sensors**: `date` (e.g. "Wednesday, 09 December 2026"), `forecast_date` (ISO date), `severity` (0–5), `colour` (AFDRS hex colour), `total_fire_ban`, `elevated`, `forecast_issued_at` (BoM issue time), `feed_published`, `feed_source` (`combined` / `vicemergency` / `individual`), `district_url` (CFA page for the district), and the staleness attributes below.

**Total Fire Ban / Elevated Fire Danger binary sensors**: `district`, `date`, `forecast_date`, `fire_danger_rating`, `total_fire_ban`, `district_url`, staleness attributes.

**Max Fire Danger Rating**: `severity`, `colour`, `any_total_fire_ban`, `any_elevated`, `worst_day`, `worst_date`, `forecast_days`, `feed_source`, `district_url`, staleness attributes.

**Heat Health Alert**: `declared` (true/false), `forecast` (list of `{date, heat}` for the coming days), `vicemergency_updated`, `stale`, `last_successful_update`.

**Thunderstorm Asthma Risk**: `elevated` (true for moderate or high), `forecast` (list of `{date, asthma}`; the forecast covers about 3 days), `vicemergency_updated`, `stale`, `last_successful_update`.

**Feed Status**: `feed_source`, `combined_failures`, `fallback_active`, `consecutive_failures`, `failed_districts`, `last_error`, `vicemergency_error`, `vicemergency_updated`, `vicemergency_feed_stale`, `feed_published`, `stale_after_minutes`, staleness attributes.

**Staleness attributes** (on most entities): `stale` (true when the data's source last published more than 30 minutes ago — the CFA feed's `pubDate` or VicEmergency's `lastUpdated`; both normally republish about every 10 minutes), `data_age_minutes`, `last_successful_update` (ISO time).

## Feed Resilience

Fire danger ratings and Total Fire Bans are fetched in this order:

1. **CFA combined RSS feed** — one request returns all 9 districts
2. **VicEmergency feed** — fetched on every update anyway (it carries the heat health and thunderstorm asthma data) and hosted separately from CFA, so it is used if the CFA combined feed fails
3. **CFA per-district RSS feeds** — one request per configured district, fetched concurrently

After 3 consecutive combined-feed failures the combined feed is only retried every 10th update (saving the timeout each time) and recovers automatically.

**A failed update never clears data.** Each district keeps its last good data with the time it was fetched, and entities stay available for up to 24 hours without a successful update. While updates are failing:

- the Feed Status sensor turns `stale` once the data was published more than 30 minutes ago (the VicEmergency widget's rule),
- every entity has `stale: true` and `data_age_minutes` attributes,
- forecast days are re-aligned to the calendar at midnight, so yesterday's forecast never shows as "today".

Heat Health Alert and thunderstorm asthma data are kept the same way when only the VicEmergency feed fails. If VicEmergency's own `lastUpdated` was already more than 30 minutes old when fetched, the feed itself is stuck (`vicemergency_feed_stale`).

The Feed Status diagnostic sensor and the Lovelace card's status indicator make this visible without checking logs.

## Lovelace Card

A custom card is included and auto-registered on install. To use it:

```yaml
type: custom:cfa-fire-forecast-card
title: Fire Danger Forecast
districts:
  - slug: central
    name: Central
```

For multiple districts:

```yaml
type: custom:cfa-fire-forecast-card
title: Fire Danger Forecast
districts:
  - slug: central
    name: Central
  - slug: north-east
    name: North East
  - slug: east-gippsland
    name: East Gippsland
```

Card options:
- `title` — Card header text (default: "Fire Danger Forecast")
- `show_title` — Set to `false` to hide the header
- `districts` — List of districts with `slug` and optional `name`

The card shows, for each district:

- the fire danger rating per day in AFDRS colours, with a flashing **TFB** badge on days of Total Fire Ban,
- a Heat Health Alert chip and/or a thunderstorm asthma chip **only** when one is declared / moderate or high (nothing on ordinary days),
- the district name (or the title, for a single district) links to CFA's page for that district.

The footer has a feed health dot: green (ok), amber (degraded/fallback), orange (stale — showing last good data, with its time) or red (failed).

## Supported Districts

| District Slug | Display Name |
|---|---|
| `central` | Central |
| `north-central` | North Central |
| `south-west` | South West |
| `northern-country` | Northern Country |
| `north-east` | North East |
| `mallee` | Mallee |
| `wimmera` | Wimmera |
| `east-gippsland` | East Gippsland |
| `west-and-south-gippsland` | West & South Gippsland |

You can add multiple districts — each creates its own set of sensors. All districts share a single request to each feed.

Not sure which district you are in? The setup form pre-selects the district nearest your Home Assistant home location (using CFA's list of councils per district). Near a district boundary, check CFA's [Find your fire weather district](https://www.cfa.vic.gov.au/warnings-restrictions/find-your-fire-weather-district) page.

## Installation

### Home Assistant Marketplace (Recommended)

Requires Home Assistant 2026.11 or later.

[![Open your Home Assistant instance and show this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=customwebsite&repository=homeassistant-4-day-forecast&category=integration)

1. Click the badge above, or go to **Settings → Marketplace**, select **Add from link** in the upper-right corner, enter `https://github.com/customwebsite/homeassistant-4-day-forecast` and select **Add**. If asked, choose **Integration** as the type
2. Open **CFA Fire Danger Forecast** in the Marketplace and install it
3. Restart Home Assistant
4. Go to **Settings → Devices & Services → Add Integration → CFA Fire Danger Forecast**

### Manual

1. Download the [latest release](../../releases/latest) zip or clone the repository
2. Copy `custom_components/cfa_fire_forecast/` (the whole folder, including `www/` and `translations/`) into your Home Assistant `config/custom_components/` directory
3. Restart Home Assistant
4. The Lovelace card is served from the integration and registered automatically on dashboards in storage (UI) mode. If you use YAML-mode resources, add it manually: URL `/cfa_fire_forecast_ui/cfa-fire-forecast-card.js`, type **JavaScript Module**

## Configuration

1. Go to **Settings → Devices & Services → Add Integration**
2. Search for **CFA Fire Danger Forecast**
3. Select your fire district from the dropdown (the district nearest your home location is pre-selected)
4. Done! Sensors will appear within moments

### Options

After adding the integration, click **Configure** on the integration page to adjust:

- **Update interval** — How often to poll the feeds (300–86400 seconds, default 300; above 1200 the data will show as stale between polls)
- **Forecast days** — How many days of forecast sensors to create (1–4, default 4)

## Automation Examples

The integration does not send notifications itself; it provides entities to automate on. These examples alert once when a Total Fire Ban is declared or fire danger is Extreme/Catastrophic, like the VicEmergency desktop widget. Replace `central` and `notify.mobile_app_your_phone` with your own.

As in the widget, each alert is sent once per day and district:

- triggering on `off` → `on` fires once per declaration; because a failed update keeps the last good data, a network blip does not make the binary sensors go `unavailable` and back, so outages shorter than 24 hours cause no repeat alerts;
- at midnight tomorrow's forecast becomes today's, which also turns the *today* sensor on. The condition below skips that roll-over (the forecast date changed), since you were already told the day before.

### Total Fire Ban declared (today or tomorrow)

```yaml
automation:
  - alias: "CFA Total Fire Ban declared"
    triggers:
      - trigger: state
        entity_id:
          - binary_sensor.cfa_central_fire_district_total_fire_ban_today
          - binary_sensor.cfa_central_fire_district_total_fire_ban_tomorrow
        from: "off"
        to: "on"
    conditions:
      # Skip the midnight roll-over of tomorrow's alert into today
      - condition: template
        value_template: >
          {{ trigger.entity_id.endswith('_tomorrow')
             or trigger.from_state.attributes.forecast_date
                == trigger.to_state.attributes.forecast_date }}
    actions:
      - action: notify.mobile_app_your_phone
        data:
          title: "Total Fire Ban"
          message: >
            Total Fire Ban {{ 'today' if trigger.entity_id.endswith('_today') else 'tomorrow' }}
            ({{ state_attr(trigger.entity_id, 'date') }}) in the
            {{ state_attr(trigger.entity_id, 'district') }} district.
          data:
            url: "{{ state_attr(trigger.entity_id, 'district_url') }}"
```

### Extreme or Catastrophic fire danger

```yaml
automation:
  - alias: "CFA elevated fire danger"
    triggers:
      - trigger: state
        entity_id:
          - binary_sensor.cfa_central_fire_district_elevated_fire_danger_today
          - binary_sensor.cfa_central_fire_district_elevated_fire_danger_tomorrow
        from: "off"
        to: "on"
      # Escalation from Extreme to Catastrophic
      - trigger: state
        entity_id:
          - sensor.cfa_central_fire_district_fire_danger_rating_today
          - sensor.cfa_central_fire_district_fire_danger_rating_tomorrow
        from: "EXTREME"
        to: "CATASTROPHIC"
    conditions:
      # Skip the midnight roll-over of tomorrow's alert into today
      - condition: template
        value_template: >
          {{ trigger.entity_id.endswith('_tomorrow')
             or trigger.from_state.attributes.forecast_date
                == trigger.to_state.attributes.forecast_date }}
    actions:
      - variables:
          day: "{{ 'today' if trigger.entity_id.endswith('_today') else 'tomorrow' }}"
          rating: "{{ state_attr(trigger.entity_id, 'fire_danger_rating') or trigger.to_state.state }}"
      - action: notify.mobile_app_your_phone
        data:
          title: "{{ rating | title }} fire danger"
          message: "Fire danger is {{ rating }} {{ day }} in the Central district."
```

### Heat Health Alert or thunderstorm asthma

```yaml
automation:
  - alias: "Heat health / thunderstorm asthma"
    triggers:
      - trigger: state
        entity_id: sensor.cfa_central_fire_district_heat_health_alert
        from: "none"
      - trigger: state
        entity_id: sensor.cfa_central_fire_district_thunderstorm_asthma_risk
        attribute: elevated
        to: true
    actions:
      - action: notify.mobile_app_your_phone
        data:
          title: "Health alert"
          message: >
            {% if trigger.entity_id.endswith('heat_health_alert') %}
              {{ trigger.to_state.state }} declared for the Central district today.
            {% else %}
              Thunderstorm asthma risk is {{ trigger.to_state.state }} today.
            {% endif %}
```

### Feed problems

```yaml
automation:
  - alias: "CFA feed problem"
    triggers:
      - trigger: state
        entity_id: sensor.cfa_central_fire_district_feed_status
        to:
          - "stale"
          - "failed"
        for: "02:00:00"
    actions:
      - action: notify.mobile_app_your_phone
        data:
          title: "CFA feed issue"
          message: >
            CFA fire data has not updated since
            {{ state_attr('sensor.cfa_central_fire_district_feed_status', 'last_successful_update') }}.
            Fire danger ratings may be out of date.
```

## Fire Danger Ratings (AFDRS)

| Rating | Severity | Colour | Icon |
|---|---|---|---|
| NO RATING | 0 | Grey `#8E8E93` | `mdi:shield-check` |
| LOW-MODERATE | 1 | Light Green `#8DC44D` | `mdi:fire` |
| MODERATE | 2 | Green `#64BF30` | `mdi:fire` |
| HIGH | 3 | Yellow `#FFE000` | `mdi:fire-alert` |
| EXTREME | 4 | Orange `#F78100` | `mdi:alert-octagon` |
| CATASTROPHIC | 5 | Dark Red `#AD0909` | `mdi:skull-crossbones` |

Colours follow the official Australian Fire Danger Rating System (AFDRS) introduced in September 2022. LOW-MODERATE is no longer issued in Victoria and is kept only for compatibility. Outside the fire season, and for the last day of the CFA feed before the Bureau's forecast reaches it, the rating is `NO RATING`.

## Data Source

- **CFA combined feed** (primary): `https://www.cfa.vic.gov.au/cfa/rssfeed/tfbfdrforecast_rss.xml`
- **VicEmergency feed** (fire danger fallback; Heat Health Alerts and thunderstorm asthma): `https://emergency.vic.gov.au/public/osom-geojson.json` — the `properties.conditions` block, per fire weather district
- **CFA per-district feeds** (last fallback): `https://www.cfa.vic.gov.au/cfa/rssfeed/{district}-firedistrict_rss.xml`
- **CFA district pages** (links): `https://www.cfa.vic.gov.au/warnings-and-restrictions/fire-bans-ratings-and-restrictions/total-fire-bans-fire-danger-ratings/{district}-fire-district`

Heat Health Alerts are issued by the Victorian Department of Health and thunderstorm asthma forecasts by the Department of Health with the Bureau of Meteorology; both are republished in the VicEmergency feed.

## Development

Parser tests run offline against saved feed samples, without Home Assistant:

```bash
python3 -m unittest discover -s tests -v
```

## Disclaimer

This information is for general reference only. Always check the [official CFA website](https://www.cfa.vic.gov.au/warnings-and-restrictions/fire-bans-ratings-and-restrictions/total-fire-bans-fire-danger-ratings) and [VicEmergency](https://emergency.vic.gov.au/respond/) for the most current fire danger ratings and restrictions.

**In case of fire emergency, call 000 immediately.**

## Credits

- **Data Source**: [Country Fire Authority (CFA)](https://www.cfa.vic.gov.au/) Victoria, Australia
- **Original WordPress Plugin**: [cfa-4-day-forecast](https://github.com/customwebsite/cfa-4-day-forecast) by Shaun Haddrill
- **Home Assistant Integration**: Adapted for the Home Assistant Marketplace
- **VicEmergency Übersicht widget**: heat health, thunderstorm asthma, district auto-detection and alerting behaviour brought across in v1.3.0

## License

MIT License — see [LICENSE](LICENSE) for details.
