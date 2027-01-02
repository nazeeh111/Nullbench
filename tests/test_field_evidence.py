"""Provenance, missing outcomes and independent check coverage."""

from __future__ import annotations

import copy
import unittest

from nullbench.model import read
from tools import field_drive as drive
from tools import field_report as report
from tools import field_review as review
from tools.field_frontier import audit
from tools.field_source import ROOT


class Evidence(unittest.TestCase):
    def test_exact_derived_report(self):
        self.assertEqual(review.index(), read(review.INDEX))
        current = review.validate()
        self.assertEqual(current, read(ROOT / "report.json"))
        self.assertFalse(current["armed"])

    def test_independent_price_rank(self):
        p = report.record("pair", "pilot")
        menu = report.record("pair", "frontier")["menu"]
        audit(menu, p)
        self.assertEqual(len(menu), 528)
        self.assertEqual(p["cheaper_pairs"], 187)
        with self.assertRaises(ValueError):
            audit(menu[1:], p)
        bad = copy.deepcopy(menu)
        bad[0]["us"] = [1, 1]
        with self.assertRaises(ValueError):
            audit(bad, p)

    def test_pitting_is_separate(self):
        s = report.surfaces()
        self.assertEqual(
            (s["counts"]["pitting"]["correct"], s["counts"]["pitting"]["missed"]), (3, 2)
        )
        self.assertEqual(s["counts"]["machined"]["correct"], 2)
        self.assertEqual(len([x for c in s["cases"] for x in c["excluded"]]), 2)
        self.assertEqual(sum(len(x["unsupported"]) for x in s["cases"]), 0)

    def test_location_retry_retains_disagreement(self):
        m = report.machinery()
        self.assertEqual(
            [(x["position"], x["matches"]) for x in m["locations"]], [(4, 0), (3, 3), (4, 3)]
        )
        self.assertFalse(any(x["credit"] for x in m["transfer"]))
        outside = m["transfer"][-1]
        self.assertEqual(outside["documented_count"], 4448)
        self.assertEqual(outside["indexed_count"], 6324)
        self.assertFalse(outside["inside"])
        self.assertFalse(outside["fresh"])

    def test_no_retrospective_lead_credit(self):
        ims = report.machinery()
        self.assertEqual(ims["search"]["remaining_min"], 4320)
        self.assertEqual(ims["watch"]["confirmation"]["until_comparison_min"], 1630)
        self.assertEqual(ims["watch"]["confirmation"]["until_last_min"], 4430)
        h = report.record("ims", "watch")["result"]
        h["trials"][0]["checks"][0]["index"] -= 1
        with self.assertRaises(ValueError):
            review.watch_checks(h)

    def test_temperature_failure_visible(self):
        t = report.impedance()
        self.assertEqual(
            t["counts"]["pair"]["fast"], {"confirmed": 4, "unconfirmed": 2, "no-alert": 1}
        )
        self.assertEqual(t["counts"]["cold"]["fast"], {"confirmed": 1, "unconfirmed": 7})
        self.assertEqual(t["relative_training"], {"ambiguous": 24, "0": 2088})
        self.assertEqual(t["counts"]["pair"]["separation"], {"unconfirmed": 7})

    def test_cost_only_on_consistently_supported_blocks(self):
        c = report.cells()
        self.assertEqual(c["totals"]["discharges"], 2254)
        self.assertEqual(c["totals"]["repeated_fail"], 253)
        self.assertEqual(c["reduced"]["replay_blocks"], 244)
        self.assertEqual(c["reduced"]["possible_readings"], 96670)
        self.assertEqual(c["reduced"]["paid_readings"], 3385)
        self.assertEqual(c["alternate"]["outcomes"], {"pass_pass": 18, "fail_fail": 54})
        self.assertEqual(sum(i["later_same"] for i in c["cases"]), 2)
        self.assertEqual(sum(i["later_different"] for i in c["cases"]), 3)


class Censoring(unittest.TestCase):
    def sensor(self, pending=0, hours=200, realloc=0, flag=0, unc=0):
        return drive.Day("reference", 300, flag, hours, 100, realloc, unc, pending)

    def test_operator_flag_not_an_independent_measurement(self):
        v = drive.Later()
        v.add(1, self.sensor(), self.sensor(flag=1))
        v.add(2, self.sensor(), self.sensor(realloc=2))
        self.assertEqual(v.verdicts(), dict(operator="yes", media="no", both="no", prior="no"))

    def test_missing_days_are_not_negative(self):
        v = drive.Later()
        for i in range(30):
            v.add(i, self.sensor(), self.sensor() if i != 2 else None)
        self.assertTrue(all(x == "unknown" for x in v.verdicts().values()))

    def test_matching_no_controls_reused(self):
        group = {
            "a": self.sensor(pending=5),
            "b": self.sensor(pending=1),
            "x": self.sensor(hours=205),
            "y": self.sensor(hours=930),
        }
        self.assertEqual(drive.pair(group), [["a", "x"]])
        group["y"] = self.sensor(hours=920)
        self.assertEqual(drive.pair(group), [["a", "x"], ["b", "y"]])

    def test_daily_input_fails_closed(self):
        header = ",".join(drive.FIELDS) + "\n"
        line = "2016-05-31,DEMO,MODEL,1000,0,100,98,0,,3\n"
        records, meta = drive.snapshot("2016-05-31.csv", (header + 2 * line).encode())
        self.assertIsNone(records["DEMO"])
        self.assertEqual(meta["duplicates_or_blank"], 1)
        with self.assertRaises(ValueError):
            drive.snapshot("2016-06-30.csv", (header + line).encode())

    def test_missing_bounds(self):
        s = report.drive()
        self.assertEqual(s["differences"]["operator"], [-8, 39])
        self.assertEqual(s["alert"]["counts"]["operator"]["yes"], 14)
        self.assertEqual(s["control"]["counts"]["operator"]["yes"], 0)
        self.assertEqual(s["alert"]["counts"]["prior"]["yes"], 0)
