import unittest
from pathlib import Path

from nullbench.model import read
from tests.test_core import tmp
from tools.width import bins, compare, limits, raw_ramp, run, select


class WidthRule(unittest.TestCase):
    def test_rational_and_touch(self):
        self.assertEqual(limits(8, 1024)[1], 1)
        self.assertEqual(limits(0, 50), (0, 0, 0))
        self.assertEqual(limits(100, 100), (128, 128, 128))
        self.assertEqual(compare(11, 11 + 9 * 31)["verdict"], "uncertain")
        self.assertEqual(compare(9, 9 + 11 * 31)["verdict"], "pass")
        with self.assertRaises(ValueError):
            limits(0, 0)
        with self.assertRaises(ValueError):
            limits(2, 1)

    def test_equal_scores_and_no_hit(self):
        a = [10] * 4096
        units = dict(rp2040adc1=a, rp2040adc2=a)
        self.assertEqual(select(units)["additional"], [])
        for k in (99, 311):
            a[k] = 80
        self.assertEqual(select(units)["additional"], [99])
        with self.assertRaises(ValueError):
            select(dict(**units, rp2040adc3=a))
        a[256] = 100
        with self.assertRaises(ValueError):
            select(units)

    def test_edges_and_file_shape(self):
        h = [1] * 4095
        self.assertEqual(bins(h)(4031), [1, 128])
        self.assertEqual(bins(h)(64), [1, 128])
        with self.assertRaises(ValueError):
            bins(h)(4032)
        h[511] = -1
        with self.assertRaises(ValueError):
            bins(h)
        with tmp() as f:
            p = Path(f) / "raw.csv"
            for fragment in (
                "1," + "8," * 11 + "9",
                "0," + "2," * 11 + "4100",
                "0," + "8," * 11 + "3",
            ):
                p.write_text(fragment)
                with self.assertRaises(ValueError):
                    raw_ramp(p)

    def test_held_out_and_independent_replay(self):
        d = run()
        self.assertEqual(
            d["totals"],
            dict(comparison_pass_to_pass=5, discovery_pass_to_fail=2, transfer_pass_to_fail=3),
        )
        self.assertEqual(d["agreeing_halves"], 20)
        self.assertEqual((d["independent"]["before"], d["independent"]["after"]), ("pass", "fail"))
        self.assertGreater(d["independent"]["decisions"]["511"]["lower"], 7.7)
        policy = read("output/width/suite.json")
        self.assertEqual(policy["additional"], [511])
        self.assertEqual(policy["candidates"], 3963)
        audit = read("output/width/audit.json")
        self.assertEqual(audit["selected"], 511)
        self.assertEqual(audit["ratios_checked"], 558)
