"""Offline tests for the feed parsers (no Home Assistant needed).

Run from the repository root:  python3 -m unittest discover -s tests -v

Fixtures are real CFA and VicEmergency feeds saved on 9 December 2026
(VicEmergency trimmed to its properties block).
"""

from __future__ import annotations

import copy
import importlib
import json
import sys
import types
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "cfa_fire_forecast"
FIXTURES = Path(__file__).with_name("fixtures")

# Load const.py and parser.py without running the package __init__ (which
# needs Home Assistant).
_pkg = types.ModuleType("cfa_fire_forecast")
_pkg.__path__ = [str(COMPONENT)]
sys.modules.setdefault("cfa_fire_forecast", _pkg)
parser = importlib.import_module("cfa_fire_forecast.parser")

COMBINED = (FIXTURES / "cfa_combined_2026-12-09.xml").read_bytes()
CENTRAL = (FIXTURES / "cfa_central_2026-12-09.xml").read_bytes()
VIC = json.loads((FIXTURES / "vicemergency_2026-12-09.json").read_text())

ALL = [
    "central", "east-gippsland", "mallee", "north-central", "north-east",
    "northern-country", "south-west", "west-and-south-gippsland", "wimmera",
]


def _item(desc: str, title: str = "Saturday, 10 January 2026") -> str:
    return (
        "<?xml version='1.0' encoding='utf-8'?><rss version='2.0'><channel>"
        "<title>t</title><pubDate>Sat, 10 Jan 2026 00:00:00 GMT</pubDate>"
        f"<item><title>{title}</title><description><![CDATA[{desc}]]></description></item>"
        "<item><title>Fire restrictions by municipality</title><description>x</description></item>"
        "</channel></rss>"
    )


def _tfb_lines(yes: set[str]) -> str:
    names = {
        "central": "Central", "east-gippsland": "East Gippsland", "mallee": "Mallee",
        "north-central": "North Central", "north-east": "North East",
        "northern-country": "Northern Country", "south-west": "South West",
        "west-and-south-gippsland": "West and South Gippsland", "wimmera": "Wimmera",
    }
    tfb = "".join(
        f"{names[s]}: {'YES - TOTAL FIRE BAN IN FORCE' if s in yes else 'NO - RESTRICTIONS MAY APPLY'}<br>"
        for s in ALL
    )
    fdr = "".join(f"{names[s]}: {'EXTREME' if s in yes else 'HIGH'}<br>" for s in ALL)
    return (
        f"<p>{tfb}</p><p>Fire Danger Ratings<br/>Bureau of Meteorology forecast issued at: "
        f"Friday, 09 January 2026 04:30 PM</p><p>{fdr}</p>"
    )


class CfaRssTests(unittest.TestCase):
    def test_combined_real_feed(self) -> None:
        result = parser.parse_cfa_combined(COMBINED)
        self.assertEqual(sorted(result), ALL)
        central = result["central"]["forecasts"]
        # Five items: the fifth day is a "NO RATING" placeholder until the
        # BoM forecast reaches it.
        self.assertEqual(
            [f["date"] for f in central],
            ["2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"],
        )
        self.assertEqual(central[4]["rating"], "NO RATING")
        self.assertEqual(central[0]["rating"], "MODERATE")
        self.assertEqual(result["mallee"]["forecasts"][0]["rating"], "HIGH")
        self.assertEqual(result["northern-country"]["forecasts"][1]["rating"], "MODERATE")
        for slug in ALL:
            for f in result[slug]["forecasts"]:
                self.assertIs(f["total_fire_ban"], False, slug)
                self.assertNotEqual(f["rating"], "UNKNOWN", slug)
        self.assertEqual(central[0]["issued_at"], "Wednesday, 09 December 2026 05:30 AM")
        self.assertEqual(result["central"]["pub_date"], "Wed, 09 Dec 2026 00:39:17 GMT")

    def test_district_real_feed(self) -> None:
        result = parser.parse_cfa_district(CENTRAL, "central")
        self.assertEqual(
            [f["rating"] for f in result["forecasts"]], ["MODERATE"] * 4 + ["NO RATING"]
        )
        self.assertFalse(any(f["total_fire_ban"] for f in result["forecasts"]))

    def test_other_district_never_used(self) -> None:
        # The old parser fell back to the first rating in the item.
        result = parser.parse_cfa_district(CENTRAL, "wimmera")
        self.assertEqual({f["rating"] for f in result["forecasts"]}, {"UNKNOWN"})

    def test_tfb_per_district_lines(self) -> None:
        desc = (
            "<p>Today, Sat, 10 Jan 2026 has been declared a day of Total Fire Ban "
            "in the North Central and Mallee districts.</p>" + _tfb_lines({"north-central", "mallee"})
        )
        result = parser.parse_cfa_combined(_item(desc))
        tfb = {s: result[s]["forecasts"][0]["total_fire_ban"] for s in ALL}
        self.assertEqual({s for s, v in tfb.items() if v}, {"north-central", "mallee"})
        self.assertEqual(result["north-central"]["forecasts"][0]["rating"], "EXTREME")
        self.assertEqual(result["central"]["forecasts"][0]["rating"], "HIGH")
        self.assertEqual(result["central"]["forecasts"][0]["date"], "2026-01-10")

    def test_tfb_sentence_only(self) -> None:
        # Per-district feeds have no YES/NO lines, only the sentence.
        desc = (
            "<p>Today, Sat, 10 Jan 2026 has been declared a day of Total Fire Ban in the "
            "North Central, West and South Gippsland districts.</p>"
            "<p>Central: HIGH</p>"
        )
        raw = _item(desc)
        self.assertFalse(parser.parse_cfa_district(raw, "central")["forecasts"][0]["total_fire_ban"])
        self.assertTrue(parser.parse_cfa_district(raw, "north-central")["forecasts"][0]["total_fire_ban"])
        self.assertTrue(
            parser.parse_cfa_district(raw, "west-and-south-gippsland")["forecasts"][0]["total_fire_ban"]
        )
        self.assertFalse(parser.parse_cfa_district(raw, "mallee")["forecasts"][0]["total_fire_ban"])

    def test_tfb_statewide(self) -> None:
        desc = (
            "<p>Today, Sat, 10 Jan 2026 has been declared a day of Total Fire Ban "
            "for the whole State of Victoria.</p><p>Central: EXTREME</p>"
        )
        for slug in ALL:
            self.assertTrue(parser.parse_cfa_district(_item(desc), slug)["forecasts"][0]["total_fire_ban"])

    def test_not_tfb_sentence(self) -> None:
        desc = "<p>Today, Sat, 10 Jan 2026 is not currently a day of Total Fire Ban.</p><p>Central: HIGH</p>"
        f = parser.parse_cfa_district(_item(desc), "central")["forecasts"][0]
        self.assertFalse(f["total_fire_ban"])
        self.assertEqual(f["rating"], "HIGH")

    def test_bom_and_ampersand(self) -> None:
        desc = "<p>West &amp; South Gippsland: CATASTROPHIC</p>"
        raw = b"\xef\xbb\xbf" + _item(desc).encode()
        f = parser.parse_cfa_district(raw, "west-and-south-gippsland")["forecasts"][0]
        self.assertEqual(f["rating"], "CATASTROPHIC")

    def test_empty_feed_raises(self) -> None:
        raw = "<rss><channel><title>t</title></channel></rss>"
        with self.assertRaises(ValueError):
            parser.parse_cfa_combined(raw)


class VicEmergencyTests(unittest.TestCase):
    def test_real_feed(self) -> None:
        vic = parser.parse_vicemergency(VIC)
        self.assertEqual(vic["updated"], VIC["properties"]["lastUpdated"])
        self.assertTrue(parser.has_fire_ratings(vic))
        central = vic["districts"]["central"]["forecasts"]
        self.assertEqual(
            [f["date"] for f in central],
            ["2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12"],
        )
        self.assertEqual(central[0]["heat"], "none")
        self.assertEqual(central[0]["asthma"], "minor")
        self.assertEqual(central[2]["asthma"], "none")
        self.assertIsNone(central[3]["asthma"])  # asthma forecast is 3 days only
        self.assertFalse(any(f["total_fire_ban"] for f in central))

    def test_matches_cfa(self) -> None:
        cfa = parser.parse_cfa_combined(COMBINED)
        vic = parser.parse_vicemergency(VIC)
        for slug in ALL:
            self.assertEqual(
                [f["rating"] for f in cfa[slug]["forecasts"][:4]],
                [f["rating"] for f in vic["districts"][slug]["forecasts"]],
                slug,
            )

    def test_alerts_and_tfb(self) -> None:
        data = copy.deepcopy(VIC)
        fc = data["properties"]["conditions"]["forecasts"][0]
        fc["tfb"]["North Central"] = "YES - TOTAL FIRE BAN IN FORCE"
        fc["fdr"]["North Central"] = "CATASTROPHIC"
        fc["fdr"]["Central"] = ""
        fc["heat"]["North Central"] = "Heat Health Alert"
        fc["asthma"]["North Central"] = "High"
        vic = parser.parse_vicemergency(data)
        nc = vic["districts"]["north-central"]["forecasts"][0]
        self.assertTrue(nc["total_fire_ban"])
        self.assertEqual(nc["rating"], "CATASTROPHIC")
        self.assertEqual(nc["heat"], "Heat Health Alert")
        self.assertEqual(nc["asthma"], "high")
        self.assertTrue(parser.asthma_elevated(nc["asthma"]))
        self.assertFalse(parser.asthma_elevated("minor"))
        self.assertEqual(vic["districts"]["central"]["forecasts"][0]["rating"], "NO RATING")
        self.assertFalse(vic["districts"]["central"]["forecasts"][0]["total_fire_ban"])

    def test_undated_today_used_when_no_dated_forecast(self) -> None:
        data = copy.deepcopy(VIC)
        cond = data["properties"]["conditions"]
        cond["forecasts"] = cond["forecasts"][1:]  # drop today's dated block
        cond["fdr"]["Mallee"] = "EXTREME"
        vic = parser.parse_vicemergency(data)
        mallee = vic["districts"]["mallee"]["forecasts"]
        self.assertEqual(mallee[0]["date"], "2026-12-09")
        self.assertEqual(mallee[0]["rating"], "EXTREME")
        self.assertEqual(len(mallee), 4)

    def test_no_conditions(self) -> None:
        with self.assertRaises(ValueError):
            parser.parse_vicemergency({"properties": {}})
        with self.assertRaises(ValueError):
            parser.parse_vicemergency(b"not json")


class HelperTests(unittest.TestCase):
    def test_align_days_after_midnight(self) -> None:
        days = parser.parse_cfa_combined(COMBINED)["central"]["forecasts"]
        slots = parser.align_days(days, date(2026, 12, 10))
        self.assertEqual(slots[0]["date"], "2026-12-10")
        self.assertEqual(slots[3]["date"], "2026-12-13")
        self.assertIsNone(parser.align_days(days, date(2026, 12, 11))[3])
        same = parser.align_days(days, date(2026, 12, 9))
        self.assertEqual([s["date"] for s in same], [d["date"] for d in days[:4]])
        self.assertEqual(parser.align_days(days, date(2026, 12, 20)), [None] * 4)

    def test_align_days_without_dates(self) -> None:
        days = [{"date": None, "rating": "HIGH"}, {"date": None, "rating": "MODERATE"}]
        self.assertEqual(
            [s and s["rating"] for s in parser.align_days(days, date(2026, 1, 1))],
            ["HIGH", "MODERATE", None, None],
        )

    def test_nearest_district(self) -> None:
        self.assertEqual(parser.nearest_district(-37.81, 144.96), "central")  # Melbourne
        self.assertEqual(parser.nearest_district(-36.36, 146.32), "north-east")  # Wangaratta
        self.assertEqual(parser.nearest_district(-37.83, 147.61), "east-gippsland")  # Bairnsdale
        self.assertEqual(parser.nearest_district(-34.19, 142.16), "mallee")  # Mildura
        self.assertIsNone(parser.nearest_district(-33.87, 151.21))  # Sydney
        self.assertIsNone(parser.nearest_district(None, None))

    def test_pub_date(self) -> None:
        cfa = parser.parse_pub_date("Wed, 09 Dec 2026 00:39:17 GMT")
        vic = parser.parse_pub_date("2026-12-09T00:39:20.453Z")
        self.assertEqual((vic - cfa).total_seconds(), 3.453)
        self.assertIsNone(parser.parse_pub_date("garbage"))
        self.assertIsNone(parser.parse_pub_date(None))

    def test_normalisers(self) -> None:
        self.assertEqual(parser.normalise_rating("high"), "HIGH")
        self.assertEqual(parser.normalise_rating("Low - Moderate"), "LOW-MODERATE")
        self.assertEqual(parser.normalise_rating(""), "NO RATING")
        self.assertEqual(parser.normalise_rating("weird"), "UNKNOWN")
        self.assertEqual(parser.normalise_heat("Not Declared"), "none")
        self.assertEqual(parser.normalise_heat(" Extreme  Heat "), "Extreme Heat")
        self.assertEqual(parser.normalise_asthma("Moderate"), "moderate")
        self.assertIsNone(parser.normalise_asthma(None))
        self.assertEqual(parser.parse_title_date("Wednesday, 09 December 2026"), date(2026, 12, 9))
        self.assertIsNone(parser.parse_title_date("Today"))


if __name__ == "__main__":
    unittest.main()
