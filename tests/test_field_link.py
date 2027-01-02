"""Counterexample geometry, a second decoder and a synthetic unfamiliar link."""

from __future__ import annotations

import itertools
import random
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from nullbench.model import read
from tools import field_adc, field_fixed, field_linear, field_link, field_results
from tools.field_linear import Point
from tools.field_source import ROOT


class Geometry(unittest.TestCase):
    def test_interpolation_never_overclaims(self):
        rng = random.Random(127113)
        for trial in range(300):
            count = sorted(rng.sample(range(1000, 50000), 3))
            refs = sorted(rng.sample(range(1000, 80000), 3))
            group = [Point(j, v, y) for j, (v, y) in enumerate(zip(count, refs, strict=True))]
            u = rng.randrange(0, 170)
            low = field_linear.lower(*group, u)
            if low > 0:
                self.assertFalse(field_linear.can_fit(group, u, (low - 1) // 2))
            if min(count[1] - count[0], count[2] - count[1]) <= 2 * u:
                self.assertEqual(low, 0)
                continue
            for delta in itertools.product((-u, u), repeat=3):
                a, b, c = [t.x + p for t, p in zip(group, delta, strict=True)]
                actual = abs(refs[1] - refs[0] - Fraction((refs[2] - refs[0]) * (b - a), c - a))
                self.assertGreaterEqual(actual, low)

    def test_vertical_collapse(self):
        rows = [Point(0, 42, 0), Point(1, 42, 500)]
        self.assertFalse(field_linear.can_fit(rows, 0, 249))
        self.assertTrue(field_linear.can_fit(rows, 0, 250))
        self.assertTrue(field_linear.can_fit(rows, 1, 0))
        self.assertIsNone(field_linear.affine_fit(rows, 1, 249))

    def test_zero_width_and_overlap(self):
        a = [Point(i, i * 1200, 5000 + i * 330) for i in range(12)]
        self.assertFalse(field_linear.propose(a, 0, 0, 1)[1]["decisive"])
        m, c = field_linear.affine_fit(a, 0, 0)
        self.assertEqual((m, c), (Fraction(11, 40), 5000))
        self.assertIsNone(field_linear.affine_fit(a, 5, 0))

    def test_reported_mean_alias(self):
        a, b = Point(0, 4094999, 3000000), Point(1, 4094500, 3100000)
        q = field_adc.alias([a, b])
        self.assertFalse(q["identical_means"])
        self.assertEqual(q["minimum_error_uv"], 48000)
        self.assertEqual(q["status"], "conflict")
        self.assertEqual(field_adc.alias([a])["status"], "none")

    def test_unavailable_repeat(self):
        p = [Point(1, 20, 10), Point(2, 30, 200)]
        self.assertIsNone(field_adc.find(p, [10, 20], 300))
        self.assertIsNone(field_adc.find(p, [9, 200], 0))

    def test_every_erasure(self):
        data = read(ROOT / "adc/verification.json")["results"]
        for k in ("c3", "loop"):
            trial = data[k]["test"]
            self.assertEqual((trial["recoverable_triples"], trial["fittable_pairs"]), (0, 6))
            self.assertTrue(min(trial["subsets_milli"]) > field_adc.MODEL[k]["limit"])
        self.assertEqual(data["c3"]["alias"]["minimum_error_uv"], 83500)


def rows(delta=0):
    # Two slopes meeting at the 2048 boundary, with a gain ratio of two.
    result = []
    for code in range(256):
        counts = 512 + 8 * code if code < 192 else 2048 + 16 * (code - 192)
        result.append(Point(code, counts * 1000 + delta, code * 1000))
    return result


def csv_bytes(sweep):
    return ("code,raw_mean\n" + "".join(f"{p.index},{p.x / 1000:.3f}\n" for p in sweep)).encode()


class Decoder(unittest.TestCase):
    def test_fixed_monotonicity_and_no_overflow(self):
        d = read(ROOT / "adc/fixed.json")
        m = d["model"]
        self.assertEqual(field_fixed.proof(m), d["full"])
        self.assertEqual(d["full"]["positions"], 262081)
        self.assertEqual(m["shift"], 7)
        self.assertLess(d["full"]["worst_product"] + 4095, 2**31)
        self.assertEqual([len(x["misses"]) for x in d["replay"]], [0, 0, 7, 19])
        for v in (-1, True, 262081):
            with self.assertRaises(ValueError):
                field_fixed.estimate(m, v)

    def test_independent_hinge_shape(self):
        p = field_fixed.fit(rows())
        self.assertIsNotNone(p)
        self.assertEqual(p["knee_slot"], 16)
        self.assertFalse(field_fixed.assess(p, rows(), 4000)["misses"])
        self.assertFalse(field_fixed.assess(p, rows(1000), 4000)["misses"])
        self.assertTrue(field_fixed.assess(p, rows(50000), 4000)["misses"])
        self.assertGreater(len(field_fixed.cpp(p)), 160)

    def test_adversarial_endpoints(self):
        d = read(ROOT / "adc/fixed.json")
        model = d["model"]
        a = field_fixed.assess(model, rows(), 1500)
        scores = [
            abs(field_fixed.estimate(model, j) - y)
            for lo, hi, y in field_fixed.bands(rows(), 1500)
            for j in range(lo, hi + 1)
        ]
        self.assertEqual(max(scores), a["worst_q8"])

    def test_new_link_discovery_and_hold(self):
        p = field_link.proposal(rows())
        self.assertEqual(p["status"], "needs-repeat")
        with self.assertRaises(ValueError):
            field_link.review(p, rows())
        v = field_link.review(p, rows(120))
        self.assertTrue(v["observed"])
        self.assertTrue(v["repair"]["passed"])
        self.assertEqual(v["regression"]["prior"], [0, 255])
        self.assertEqual(len(v["regression"]["additions"]), 2)
        bad = field_link.review(p, rows(50000))
        self.assertFalse(bad["observed"])
        self.assertIsNone(bad["regression"])

    def test_correctly_linear_board(self):
        data = [Point(n, 15000 * n + 14000, n * 1000) for n in range(256)]
        claim = field_link.proposal(data)
        self.assertEqual(claim["status"], "hold")
        self.assertIsNone(claim["model"])

    def test_csv_and_wrong_command(self):
        b = csv_bytes(rows())
        self.assertEqual(field_link.sweep(b), rows())
        self.assertEqual(field_link.sweep(csv_bytes(rows()[::-1])), rows())
        for bad in (
            b.replace(b"0,512", b"0.0001,512"),
            b.replace(b"0,512", b"0,-512"),
            b[:-19],
            b + b"255,3\n",
        ):
            with self.assertRaises(ValueError):
                field_link.sweep(bad)

    def test_cli_persists_and_rechecks(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
            d = Path(scratch).resolve()
            out = d / "records"
            a, b, c = [d / (k + ".csv") for k in "abc"]
            a.write_bytes(csv_bytes(rows()))
            b.write_bytes(csv_bytes(rows(500)))
            with self.assertRaises(ValueError):
                field_link.execute("verify", out, a, b)
            p = field_link.execute("fit", out, a)
            review = field_link.execute("verify", out, a, b)
            self.assertEqual(field_link.execute("verify", out, a, b, check=True), review)
            keys = p["request"]
            c.write_bytes(csv_bytes([rows(500)[i] for i in keys]))
            with self.assertRaises(ValueError):
                field_link.execute("screen", out, a, b, c)
            c.write_bytes(csv_bytes([rows(700)[i] for i in keys]))
            step = field_link.execute("screen", out, a, b, c)
            self.assertEqual(step["limited_to"], keys)
            self.assertTrue(step["corrected"]["passed"])
            (out / "decoder.cpp").write_text("bad")
            with self.assertRaises(ValueError):
                field_link.execute("screen", out, a, b, c, True)

    def test_all_or_nothing_on_competing_file(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            p = Path(temp).resolve()
            (p / "second").write_bytes(b"existing")
            with self.assertRaises(ValueError):
                field_link.deliver(p, {"first": b"x", "second": b"other"}, False)
            self.assertFalse((p / "first").exists())
            self.assertEqual((p / "second").read_bytes(), b"existing")

    def test_verify_extensions(self):
        field_results.review()
        c = field_results.conversion()
        self.assertTrue(c["initial"]["endpoint_pass"])
        self.assertEqual(c["initial"]["direct_misses"], 246)
        self.assertEqual(c["initial"]["certain_misses"], 243)
        self.assertEqual(c["guarded"][1]["worst_q8"], 478)
