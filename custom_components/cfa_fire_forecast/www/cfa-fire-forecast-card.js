/**
 * CFA Fire Danger Forecast Card — Compact
 * Optimised for narrow columns (1/3 width dashboards) with 1–2 districts.
 *
 * Served and registered automatically by the integration at
 * /cfa_fire_forecast_ui/cfa-fire-forecast-card.js (JavaScript Module).
 *
 * Shows the 4-day fire danger outlook with Total Fire Ban flags. A Heat
 * Health Alert or a moderate/high thunderstorm asthma forecast appears under
 * a district only when there is one. District names link to CFA's page for
 * the district. The footer shows feed health and when data is stale.
 *
 * Config:
 *   type: custom:cfa-fire-forecast-card
 *   title: Fire Danger Forecast
 *   districts:
 *     - slug: central
 *       name: Central
 */

// Official AFDRS colours
const RATING_COLOURS = {
  "NO RATING":     { bg: "#8E8E93",  text: "#FFFFFF", label: "No rating" },
  "LOW-MODERATE":  { bg: "#8DC44D",  text: "#FFFFFF" },
  "MODERATE":      { bg: "#64BF30",  text: "#FFFFFF" },
  "HIGH":          { bg: "#FFE000",  text: "#1E1E20" },
  "EXTREME":       { bg: "#F78100",  text: "#FFFFFF" },
  "CATASTROPHIC":  { bg: "#AD0909",  text: "#FFFFFF" },
  "UNKNOWN":       { bg: "#616161",  text: "#FFFFFF", label: "\u2013" },
};

const FEED_STATUS_META = {
  "ok":       { colour: "#4EA346", label: "Feed OK" },
  "degraded": { colour: "#F5A623", label: "Feed degraded \u2014 using fallback" },
  "stale":    { colour: "#F78100", label: "Updates failing \u2014 showing last good data" },
  "failed":   { colour: "#CC2200", label: "Feed unavailable" },
};
const FEED_STATUS_RANK = { ok: 0, degraded: 1, stale: 2, failed: 3 };

const CFA_FDR_URL = "https://www.cfa.vic.gov.au/warnings-and-restrictions/fire-bans-ratings-and-restrictions/total-fire-bans-fire-danger-ratings";

const HEAT_URL = "https://www.health.vic.gov.au/environmental-health/heat-health-alert-status";
const ASTHMA_URL = "https://www.health.vic.gov.au/environmental-health/epidemic-thunderstorm-asthma-risk-forecast";
const TFB_URL = "https://www.cfa.vic.gov.au/warnings-restrictions/fire-bans-ratings-and-restrictions/about-total-fire-bans";

function esc(v) {
  return String(v == null ? "" : v).replace(/[&<>"']/g, function(c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
  });
}

const DAY_KEYS = ["today", "tomorrow", "day_3", "day_4"];

function shortDay(dateLabel, index) {
  if (index === 0) return "Today";
  if (index === 1) return "Tmrw";
  if (!dateLabel) return "Day " + (index + 1);
  const map = { monday:"Mon", tuesday:"Tue", wednesday:"Wed", thursday:"Thu", friday:"Fri", saturday:"Sat", sunday:"Sun" };
  const first = dateLabel.split(",")[0].trim().toLowerCase();
  return map[first] || dateLabel.split(",")[0].trim().slice(0, 3);
}

function shortDate(dateLabel) {
  if (!dateLabel) return "";
  try {
    // ISO dates ("2026-12-09") are read as local noon so the day can't shift
    const d = /^\d{4}-\d{2}-\d{2}$/.test(dateLabel) ? new Date(dateLabel + "T12:00:00") : new Date(dateLabel);
    if (isNaN(d.getTime())) return "";
    return d.toLocaleDateString("en-AU", { day: "numeric", month: "short" });
  } catch (_) { return ""; }
}

class CfaFireForecastCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  setConfig(config) {
    if (!config.districts || !Array.isArray(config.districts) || config.districts.length === 0) {
      throw new Error("Define at least one district.");
    }
    this._config = config;
  }

  getCardSize() {
    return 3 + (this._config.districts ? this._config.districts.length : 1);
  }

  // Entity ids follow the district's display name (e.g. "West & South Gippsland"
  // -> cfa_west_south_gippsland_...), not its slug, so find the prefix from the
  // entity whose district_url names this slug; fall back to the slug form.
  _prefix(slug) {
    const want = "/" + slug + "-fire-district";
    for (const id in this._hass.states) {
      if (!id.startsWith("sensor.cfa_") || !id.endsWith("_fire_district_fire_danger_rating_today")) continue;
      const st = this._hass.states[id];
      const url = st && st.attributes && st.attributes.district_url;
      if (url && url.endsWith(want)) return id.slice("sensor.".length, -"fire_danger_rating_today".length);
    }
    return "cfa_" + slug.replace(/-/g, "_") + "_fire_district_";
  }

  _getEntities(slug) {
    if (!this._hass) return null;
    const base = this._prefix(slug);
    const pfx = "sensor." + base;
    const bpfx = "binary_sensor." + base;
    const e = {};
    for (const key of DAY_KEYS) {
      e[key] = {
        rating: this._hass.states[pfx + "fire_danger_rating_" + key],
        tfb:    this._hass.states[pfx + "total_fire_ban_" + key],
        tfbBin: this._hass.states[bpfx + "total_fire_ban_" + key],
      };
    }
    e.heat = this._hass.states[pfx + "heat_health_alert"];
    e.asthma = this._hass.states[pfx + "thunderstorm_asthma_risk"];
    return e;
  }

  _districtUrl(slug, ents) {
    var s = ents && ents.today && ents.today.rating;
    return (s && s.attributes && s.attributes.district_url) || (CFA_FDR_URL + "/" + slug + "-fire-district");
  }

  _healthChips(ents) {
    var h = "";
    var heat = ents && ents.heat;
    if (heat && heat.state && !["none", "unknown", "unavailable"].includes(heat.state)) {
      h += '<a class="chip heat" href="' + HEAT_URL + '" target="_blank" rel="noopener" title="Heat Health Alert for this district today \u2014 open the Department of Health page">\uD83C\uDF21\uFE0F ' + esc(heat.state) + '</a>';
    }
    var asthma = ents && ents.asthma;
    if (asthma && asthma.attributes && asthma.attributes.elevated) {
      h += '<a class="chip asthma" href="' + ASTHMA_URL + '" target="_blank" rel="noopener" title="Epidemic thunderstorm asthma forecast for today \u2014 open the Department of Health page">Thunderstorm asthma: ' + esc(asthma.state) + '</a>';
    }
    return h;
  }

  _getFeedStatus(slug) {
    if (!this._hass) return null;
    return this._hass.states["sensor." + this._prefix(slug) + "feed_status"] || null;
  }

  _getWorstFeedStatus() {
    if (!this._config.districts) return "ok";
    var worst = "ok";
    for (var i = 0; i < this._config.districts.length; i++) {
      var s = this._getFeedStatus(this._config.districts[i].slug);
      var state = s ? s.state : "failed";
      if ((FEED_STATUS_RANK[state] || 0) > FEED_STATUS_RANK[worst]) worst = state;
    }
    return worst;
  }

  _getDayHeaders() {
    if (!this._config.districts || !this._hass) return [];
    const ents = this._getEntities(this._config.districts[0].slug);
    if (!ents) return [];
    // Only the days that have sensors (forecast days option may be < 4)
    var keys = DAY_KEYS.filter(function(key) { return ents[key] && ents[key].rating; });
    if (!keys.length) keys = DAY_KEYS;
    return keys.map(function(key) {
      var i = DAY_KEYS.indexOf(key);
      var s = ents[key] && ents[key].rating;
      var dateLabel = (s && s.attributes && s.attributes.date) || "";
      var iso = (s && s.attributes && s.attributes.forecast_date) || dateLabel;
      return { key: key, label: shortDay(dateLabel, i), date: shortDate(iso), isToday: i === 0 };
    });
  }

  _render() {
    if (!this._hass || !this._config.districts) return;
    var headers = this._getDayHeaders();
    var title = this._config.title || "Fire Danger Forecast";
    var showTitle = this._config.show_title !== false;
    var single = this._config.districts.length === 1;
    var feedStatus = this._getWorstFeedStatus();
    var fsMeta = FEED_STATUS_META[feedStatus] || FEED_STATUS_META["ok"];

    var h = '<style>' + this._css(single) + '</style><ha-card>';

    if (showTitle) {
      h += single
        ? '<a class="title" href="' + esc(this._districtUrl(this._config.districts[0].slug, this._getEntities(this._config.districts[0].slug))) + '" target="_blank" rel="noopener" title="CFA fire danger ratings for this district">' + esc(title) + '</a>'
        : '<div class="title">' + esc(title) + '</div>';
    }

    var hdUrl = esc(this._districtUrl(this._config.districts[0].slug, this._getEntities(this._config.districts[0].slug)));
    h += '<div class="wrap"><table><thead><tr>';
    if (!single) h += '<th class="dh">District</th>';
    for (var i = 0; i < headers.length; i++) {
      var hd = headers[i];
      h += '<th class="dayh"><a class="dayl" href="' + hdUrl + '" target="_blank" rel="noopener" title="CFA fire danger ratings \u2014 open the CFA page">'
        + (hd.isToday ? '<b class="tb">TODAY</b>' : '')
        + '<span class="dl">' + hd.label + '</span>'
        + '<span class="dd">' + hd.date + '</span></a></th>';
    }
    h += '</tr></thead><tbody>';

    for (var d = 0; d < this._config.districts.length; d++) {
      var dist = this._config.districts[d];
      var ents = this._getEntities(dist.slug);
      var name = dist.name || dist.slug.replace(/-/g, " ").replace(/\b\w/g, function(c) { return c.toUpperCase(); });
      h += '<tr>';
      if (!single) {
        h += '<td class="dn"><a href="' + esc(this._districtUrl(dist.slug, ents)) + '" target="_blank" rel="noopener" title="CFA fire danger ratings for ' + esc(name) + '">' + esc(name) + '</a></td>';
      }
      for (var k = 0; k < headers.length; k++) {
        var key = headers[k].key;
        var st = ents && ents[key] && ents[key].rating;
        var rating = (st && st.state) || "UNKNOWN";
        if (!RATING_COLOURS[rating]) rating = "UNKNOWN";
        var tfb = !!(ents && ents[key] && ((ents[key].tfb && ents[key].tfb.state === "Yes") || (ents[key].tfbBin && ents[key].tfbBin.state === "on")));
        var c = RATING_COLOURS[rating];
        h += '<td class="rc">'
          + '<a class="pill" href="' + esc(this._districtUrl(dist.slug, ents)) + '" target="_blank" rel="noopener" title="' + esc(c.label || rating) + ' \u2014 open the CFA fire danger ratings page" style="background:' + c.bg + ';color:' + c.text + '">' + esc(c.label || rating) + '</a>'
          + (tfb ? '<a class="tfb" href="' + TFB_URL + '" target="_blank" rel="noopener" title="Total Fire Ban \u2014 open the CFA page">\uD83D\uDD25 TFB</a>' : '')
          + '</td>';
      }
      h += '</tr>';
      var chips = this._healthChips(ents);
      if (chips) {
        h += '<tr class="hr"><td colspan="' + (headers.length + (single ? 0 : 1)) + '">' + chips + '</td></tr>';
      }
    }

    h += '</tbody></table></div>';

    // Last good data time when updates are failing
    var staleNote = "";
    if (feedStatus === "stale") {
      var fs = this._getFeedStatus(this._config.districts[0].slug);
      var last = fs && fs.attributes && fs.attributes.last_successful_update;
      if (last) {
        var t = new Date(last);
        if (!isNaN(t.getTime())) staleNote = ' (data from ' + t.toLocaleString("en-AU", { weekday: "short", hour: "2-digit", minute: "2-digit" }) + ')';
      }
    }

    // Footer with feed status indicator
    h += '<div class="ft">'
      + '<span class="fs-dot" style="background:' + fsMeta.colour + '" title="' + fsMeta.label + '"></span>'
      + (feedStatus !== "ok" ? '<span class="fs-label">' + fsMeta.label + esc(staleNote) + '</span> \u00b7 ' : '')
      + 'Data from <a href="' + CFA_FDR_URL + '" target="_blank" rel="noopener">CFA Victoria</a>'
      + '</div>';

    h += '</ha-card>';
    this.shadowRoot.innerHTML = h;
  }

  _css(single) {
    return '\
      :host {\
        --navy: #002855;\
        --navy-lt: #1a4480;\
        --navy-dk: #001a3a;\
        --gold: #F5A623;\
        --bg: var(--ha-card-background, #f4f6f9);\
        --bg2: #eef1f6;\
        --bdr: #d0d7e2;\
      }\
      ha-card {\
        overflow: hidden;\
        border-radius: 10px;\
        background: var(--bg);\
        border: 1px solid var(--bdr);\
        font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;\
      }\
      .title {\
        display: block;\
        text-decoration: none;\
        background: var(--navy-dk);\
        color: #fff;\
        font-size: 12px;\
        font-weight: 700;\
        letter-spacing: .5px;\
        padding: 8px 12px;\
        text-transform: uppercase;\
      }\
      .wrap { overflow-x: auto; }\
      table { width: 100%; border-collapse: collapse; table-layout: fixed; }\
      \
      thead th {\
        background: var(--navy);\
        color: #fff;\
        padding: 6px 3px 8px;\
        text-align: center;\
        vertical-align: middle;\
        border-right: 1px solid var(--navy-lt);\
      }\
      thead th:last-child { border-right: none; }\
      .dh {\
        text-align: left;\
        padding-left: 8px;\
        font-size: 10px;\
        font-weight: 700;\
        white-space: nowrap;\
      }\
      .dayh { min-width: 0; }\
      .dl { display: block; font-size: 11px; font-weight: 700; line-height: 1.2; }\
      .dd { display: block; font-size: 9px; font-weight: 400; opacity: .65; margin-top: 1px; }\
      .tb {\
        display: inline-block;\
        background: var(--gold);\
        color: var(--navy-dk);\
        font-size: 7px;\
        font-weight: 800;\
        letter-spacing: .5px;\
        padding: 1px 4px;\
        border-radius: 2px;\
        margin-bottom: 2px;\
        line-height: 1.4;\
      }\
      \
      tbody tr { border-bottom: 1px solid var(--bdr); }\
      tbody tr:nth-child(even) { background: var(--bg2); }\
      tbody tr:last-child { border-bottom: none; }\
      .dn {\
        padding: 8px;\
        font-size: 11px;\
        font-weight: 700;\
        color: var(--navy-dk);\
        white-space: nowrap;\
      }\
      .dn a { color: inherit; text-decoration: none; }\
      a.dayl { display: block; color: inherit; text-decoration: none; cursor: pointer; }\
      a.pill { text-decoration: none; cursor: pointer; }\
      a.pill:hover, a.dayl:hover .dl { text-decoration: underline; }\
      .dn a:hover { text-decoration: underline; }\
      tr.hr td { padding: 0 6px 6px; text-align: left; }\
      .chip {\
        display: inline-block;\
        margin: 2px 4px 0 0;\
        padding: 2px 6px;\
        border-radius: 4px;\
        font-size: 10px;\
        font-weight: 600;\
        text-decoration: none;\
        cursor: pointer;\
      }\
      .chip:hover, .tfb:hover { text-decoration: underline; }\
      .chip.heat { background: rgba(229,57,53,.15); color: #B71C1C; }\
      .chip.asthma { background: rgba(171,71,188,.18); color: #6A1B9A; }\
      .rc {\
        padding: ' + (single ? '10px 4px' : '8px 3px') + ';\
        text-align: center;\
        vertical-align: middle;\
      }\
      \
      .pill {\
        display: block;\
        margin: 0 auto;\
        padding: ' + (single ? '8px 2px' : '6px 2px') + ';\
        border-radius: 4px;\
        font-size: ' + (single ? '11px' : '9px') + ';\
        font-weight: 800;\
        letter-spacing: .3px;\
        text-transform: uppercase;\
        text-align: center;\
        box-shadow: 0 1px 3px rgba(0,0,0,.15);\
      }\
      \
      .tfb {\
        margin-top: 5px;\
        display: inline-block;\
        background: #B71C1C;\
        color: #fff;\
        font-size: 8px;\
        font-weight: 800;\
        letter-spacing: .5px;\
        padding: 2px 5px;\
        border-radius: 3px;\
        text-decoration: none;\
        cursor: pointer;\
        animation: blink 1s ease-in-out infinite;\
        box-shadow: 0 0 6px rgba(183,28,28,.5);\
      }\
      @keyframes blink {\
        0%,100% { opacity:1; box-shadow: 0 0 6px rgba(183,28,28,.5); }\
        50%     { opacity:.3; box-shadow: 0 0 16px rgba(183,28,28,.9); }\
      }\
      \
      .ft {\
        padding: 4px 10px 5px;\
        font-size: 8px;\
        color: #8a90a0;\
        text-align: right;\
        display: flex;\
        align-items: center;\
        justify-content: flex-end;\
        gap: 4px;\
      }\
      .ft a { color: var(--navy-lt); text-decoration: none; }\
      .ft a:hover { text-decoration: underline; }\
      .fs-dot {\
        display: inline-block;\
        width: 6px;\
        height: 6px;\
        border-radius: 50%;\
        flex-shrink: 0;\
        cursor: help;\
      }\
      .fs-label {\
        color: #a08050;\
        font-weight: 600;\
      }\
    ';
  }

  static getStubConfig() {
    return {
      title: "Fire Danger Forecast",
      districts: [{ slug: "central", name: "Central" }],
    };
  }
}

customElements.define("cfa-fire-forecast-card", CfaFireForecastCard);

window.customCards = window.customCards || [];
window.customCards.push({
  type: "cfa-fire-forecast-card",
  name: "CFA Fire Danger Forecast",
  description: "Compact CFA fire danger ratings table with Total Fire Ban, heat health and thunderstorm asthma alerts.",
  preview: true,
});

console.info(
  "%c CFA-FIRE-FORECAST %c v1.3.2 ",
  "color:#FFF;background:#002855;padding:2px 5px;border-radius:3px 0 0 3px;font-weight:bold",
  "color:#002855;background:#F5A623;padding:2px 5px;border-radius:0 3px 3px 0;font-weight:bold"
);
