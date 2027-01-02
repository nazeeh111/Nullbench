"""Regression checks on previously excluded bearing units and first-eligible durations."""

import unittest

from nullbench.model import read
from tools.field_ring_audit import audit, outcomes
from tools.field_source import ROOT


class RingTransfer(unittest.TestCase):
    def setUp(self):
        self.pilot = read(ROOT / "rings/discovery.json")["cases"]
        self.repeat = read(ROOT / "rings/verification.json")["cases"]

    def test_labels_keep_the_natural_miss(self):
        summary = audit()
        self.assertEqual(summary["KA22"]["damage"], "pitting")
        self.assertEqual(summary["KA22"]["prefix_ms"], {})
        for key in ("confirmed", "compressed"):
            self.assertEqual(summary["KA22"][key]["missed"], ["outer"])
            self.assertEqual(summary["KI08"][key]["correct"], ["inner"])
            self.assertFalse(summary["K006"][key]["correct"])
            self.assertFalse(any(row[key]["unsupported"] for row in summary.values()))
        self.assertEqual(summary["KA06"]["confirmed"]["missed"], ["outer"])
        self.assertEqual(summary["KA06"]["compressed"]["correct"], ["outer"])
        self.assertEqual(summary["KI08"]["prefix_ms"], {"inner": 2000})

    def test_later_eligible_window_cannot_replace_first(self):
        self.pilot["KA06"]["prediction"]["cost"]["outer"] = 1000
        with self.assertRaisesRegex(ValueError, "least eligible"):
            outcomes(self.pilot, self.repeat)

    def test_direct_score_and_original_order_required(self):
        q = self.repeat["KA06"]["trials"][0]
        q["direct"]["above_6db"] += 1
        with self.assertRaisesRegex(ValueError, "direct count"):
            outcomes(self.pilot, self.repeat)
        q["direct"]["above_6db"] -= 1
        q["frequency_millihz"] = q["line"]["hz_milli"]
        with self.assertRaisesRegex(ValueError, "direct frequency"):
            outcomes(self.pilot, self.repeat)

    def test_controls_and_prices_are_mandatory(self):
        self.repeat["K006"]["file"] = self.pilot["K006"]["file"]
        with self.assertRaisesRegex(ValueError, "duplicate bearing"):
            outcomes(self.pilot, self.repeat)
        del self.repeat["K006"]
        with self.assertRaisesRegex(ValueError, "incomplete bearing"):
            outcomes(self.pilot, self.repeat)

    def test_no_replacement_of_primary_by_compressed_result(self):
        self.repeat["KA06"]["confirmed"] = ["outer"]
        with self.assertRaisesRegex(ValueError, "changed confirmed"):
            outcomes(self.pilot, self.repeat)

    def test_no_deleting_a_failed_shorter_proposal(self):
        del self.pilot["KI08"]["prediction"]["menu"][1]
        with self.assertRaisesRegex(ValueError, "trial menu"):
            outcomes(self.pilot, self.repeat)
