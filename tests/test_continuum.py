from __future__ import annotations

import itertools
import math
import random
import unittest
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path

from nullbench.forest import TAU, sign
from nullbench.model import load_case, read, voltage
from tests.test_core import tmp
from tools.branch_box import (
    Clause,
    Errors,
    Port,
    assess,
    bounded_sign,
    command_spans,
    extension,
    extrema,
    first_bad,
    interval,
    network_port,
)
from tools.portfolio import issue
from tools.sequence import clip, envelope, plan, tile
from tools.variation import contains, freeze

ROOT = Path("output/sequence")


class Signs(unittest.TestCase):
    def test_stationary_edges_and_interior(self):
        # At omega ~ 6.28, let the X interval straddle zero. A quadratic
        # minimized strictly inside the box must not pass a corner test.
        limits = ((F(1), F(3)), (F(1), F(2)), (F(1, 70), F(1, 60)))
        # f = R^2 + X^2 - 4R + 3.5. Its minimum is negative at R=2, X=0.
        stationary = extrema(((1,), (-4,), (0,), (F(7, 2),)), limits, True)
        # R=1 and R=3 give the same boundary polynomial. The checker
        # deduplicates these, leaving six distinct comparisons.
        self.assertEqual(len(stationary), 6)
        self.assertEqual(sum(interval([c], 1, 1) is False for c in stationary), 1)
        self.assertIs(interval([c for c in stationary if not c.when], 1, 1), True)
        self.assertIs(interval(stationary, 1, 1), False)
        equality = ((1,), (-4,), (0,), (4,))
        self.assertFalse(interval(extrema(equality, limits, True), 1, 1))
        self.assertTrue(interval(extrema(equality, limits, False), 1, 1))
        # Increasing the constant raises the same interior minimum above zero.
        outer = extrema(((1,), (-4,), (0,), (10,)), limits, True)
        self.assertTrue(interval(outer, 1, 1))

    def test_closed_real_frequencies_and_equalities(self):
        # Positive at every integer, negative between 2 and 3. The 2±1
        # and 3±1 commands must both be excluded.
        rules = [Clause((42, -13, 1), True)]
        self.assertEqual(command_spans(rules, 1, 5, 0), [[1, 5]])
        self.assertEqual(command_spans(rules, 1, 5, 1), [[4, 4]])
        bad = first_bad(rules, 2, 3)
        self.assertLess(6, bad * bad)
        self.assertGreater(7, bad * bad)
        self.assertIsNone(first_bad([Clause((0,), False)], 2, 3))
        self.assertIsNotNone(first_bad([Clause((0,), True)], 2, 3))
        self.assertEqual(command_spans([Clause((-1,), True, ((0,),))], 2, 4, 1), [[3, 3]])

    def test_horner_conservative(self):
        rng = random.Random(112)
        for _ in range(200):
            p = tuple(rng.randint(-10, 10) for _ in range(rng.randint(1, 8)))
            a = rng.randint(0, 20)
            b = a + rng.randint(0, 8)
            observed = bounded_sign(p, a, b)
            if observed is not None:
                for j in range(12):
                    x = F(a * (11 - j) + b * j, 11)
                    self.assertEqual(observed, sign(p, x, x))

    def test_chord_bound_contains_vertices(self):
        pts = [(F(2), F(3)), (F(7), F(3)), (F(7), F(9)), (F(2), F(9))]
        for kind in (-1, 1):
            part = clip(pts, F(2), kind)
            self.assertTrue(part)
            for h in (1, 10, 1000):
                for df in (0, 1):
                    if h == 1 and df:
                        continue
                    _, L, C = envelope(part, (F(1), F(2)), h, df).box
                    for j in range(-6, 7):
                        y = (TAU * (h + F(j * df, 6))) ** 2
                        for l, v in part:
                            self.assertLessEqual(y * L[0] - 1 / C[0], y * l - v)
                            self.assertGreaterEqual(y * L[1] - 1 / C[1], y * l - v)


class Transfer(unittest.TestCase):
    def data(self, name):
        folder = ROOT / name
        case = read(folder / "case.json")
        prior = read(folder / "before.json")
        return case, next(iter(case["builds"])), prior

    def test_blind_spot_in_the_corner_design(self):
        data = read(ROOT / "interior/case.json")
        from nullbench.search import replay

        net = data["builds"]["interior"]
        four = read(ROOT / "interior/four.suite.json")
        six = read(ROOT / "interior/six.suite.json")
        self.assertEqual(replay(data, four, net)["verdict"], "pass")
        new = replay(data, six, net)
        self.assertEqual(new["verdict"], "fail")
        self.assertEqual(
            [
                v["tone"]["hz"] if "tone" in v else v["hz"]
                for v in new["readings"]
                if v["verdict"] == "fail"
            ],
            [13263],
        )
        self.assertAlmostEqual(abs(voltage(net, 13263)), 0.68490127582, places=9)
        self.assertEqual(replay(data, six, data["reference"])["verdict"], "pass")

    def test_against_direct_explicit_points(self):
        freeze()
        for name in ("ridge", "coupling", "ladder"):
            data, key, prior = self.data(name)
            cert = assess(data, key, prior)
            self.assertEqual(cert["status"], "guaranteed")
            self.assertEqual(cert, read(ROOT / name / "cover.json")["single"])
            s, ref, nets = load_case(data)
            parts = extension(ref, nets[key])
            chosen = cert["witness"]
            self.assertTrue(contains(cert, chosen))
            if name == "ridge":
                self.assertEqual(chosen["hz"], 3692)
                self.assertFalse(contains(cert, dict(hz=4165, recipe="quick")))
            h = chosen["hz"]
            u = s.recipe(chosen["recipe"]).guard
            band = s.band(h)
            for coeff in itertools.product((-1, 0, 1), repeat=3):
                values = [p[3] * (1 + x * z) for p, x, z in zip(parts, coeff, (0.05, 0.1, 0.05))]
                unit = ref + [[*p[:3], v] for p, v in zip(parts, values)]
                for delta in [-1.0, -0.29, 0.4, 1.0]:
                    v = abs(voltage(unit, h + delta))
                    self.assertTrue(v + 2 * u < band.minimum or v - 2 * u > band.maximum)
                    self.assertTrue(math.isfinite(v))

    def test_bad_inputs_and_wrong_proof(self):
        for params in [dict(r_pct=51), dict(source_hz=-1), dict(c_pct=True), dict(l_pct=1.2)]:
            with self.assertRaises(ValueError):
                Errors(**params)
        data, key, prior = self.data("match")
        s, ref, nets = load_case(data)
        with self.assertRaises(ValueError):
            extension(ref, ref)
        parts = extension(ref, nets[key])
        p = Port(network_port(ref))
        tests = read(ROOT / "match/cover.json")["lower"]["tests"]
        with self.assertRaisesRegex(ValueError, "unproved leaf"):
            tile(s, p, parts, Errors().bounds(parts), tests, 1, [0, "high"])
        no = read(ROOT / "match/cover.json")
        row = next(iter(no["support"].values()))
        row["values"][0] = "0"
        with self.assertRaisesRegex(ValueError, "outside box"):
            plan(data, key, prior, audit=no)

    def test_sequence_resume_and_tamper(self):
        data, key, prior = self.data("ridge")
        with tmp() as t:
            folder = Path(t) / "sequence"
            r = issue(data, key, prior, folder)
            self.assertEqual(r["cost_us"], 118447)
            self.assertEqual(r, issue(data, key, prior, folder, check=True))
            before = (folder / "receipt.json").read_bytes()
            other = deepcopy(data)
            other["builds"][key][-3][-1] += 1
            with self.assertRaisesRegex(ValueError, "cannot reuse"):
                issue(other, key, prior, folder)
            self.assertEqual((folder / "receipt.json").read_bytes(), before)
            changed = read(folder / "cover.json")
            changed["proof"] = [0, "high"]
            with self.assertRaisesRegex(ValueError, "proof direction"):
                plan(data, key, prior, audit=changed)
