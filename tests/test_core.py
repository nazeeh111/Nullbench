from __future__ import annotations

import itertools
import math
import random
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from nullbench.design import synthesize
from nullbench.forest import Response
from nullbench.journal import initial, inspect, strengthen
from nullbench.model import (
    Band,
    Spec,
    Tone,
    circuit,
    decision,
    decode,
    load_case,
    read,
    spice,
    voltage,
)
from nullbench.search import analyze, cover, replay
from tools.freeze import verify

DEMO = "d0ecc83aa7f77"


def case():
    return read("examples/ridge.json")


def shortcase():
    d = case()
    d["builds"] = {DEMO: d["builds"][DEMO], "control": d["reference"]}
    return d


def tmp():
    Path(".work").mkdir(exist_ok=True)
    return tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True)


class Contracts(unittest.TestCase):
    def test_document_strict(self):
        for raw in ['{"x":1,"x":2}', '{"x":NaN}', '{"x":-Infinity}']:
            with self.assertRaises(ValueError):
                decode(raw)

    def test_plan_inputs(self):
        for name in ("in\n.control", "r1", "C", "X1", "C1 print all", "L1.1"):
            with self.assertRaises(ValueError):
                circuit([[name, "in", "out", 1], ["R2", "out", "0", 1]])
        for value in (0, -1, True, float("nan"), float("inf"), "1k"):
            with self.assertRaises(ValueError):
                circuit([["R1", "in", "out", value], ["C1", "out", "0", 1e-9]])
        for net in (
            [["R1", "in", "out", 5]],
            [["R1", "in", "out", 1], ["R2", "0", "a", 1]],
            [["R1", "in", "out", 1], ["R1", "0", "out", 1]],
        ):
            with self.assertRaises(ValueError):
                circuit(net)

    def test_spec_domain(self):
        b = case()["spec"]
        for field, value in (
            ("name", "../x"),
            ("fixed_us", -1),
            ("settle_cycles", True),
            ("transfer_us", 0),
            ("legacy", []),
            ("legacy", [{"hz": 998, "recipe": "quick"}]),
            ("bands", b["bands"] * 2),
            ("recipes", [{"name": "other", "guard": 0.1, "records": 2}]),
        ):
            with self.assertRaises(ValueError):
                Spec.parse({**b, field: value})

    def test_overlap_never_decisive(self):
        b = Band("main", 100, 200, 0.5, 1.0)
        for g, v in (
            (0.25, "fail"),
            (0.375, "uncertain"),
            (0.625, "pass"),
            (0.875, "pass"),
            (1.125, "uncertain"),
            (1.25, "fail"),
        ):
            self.assertEqual(decision(b, g, 0.125), v)
        self.assertEqual(decision(Band("stop", 100, 220, 0, 0.4), 0.001, 0.012), "pass")

    def test_disconnected_and_singular(self):
        with self.assertRaises(ValueError):
            voltage(
                [
                    ["C1", "in", "out", 1e-6],
                    ["L1", "out", "0", 1 / ((2 * math.pi * 1000) ** 2 * 1e-6)],
                ],
                1000,
            )

    def test_generator(self):
        v = verify()
        self.assertTrue(v["files"])
        self.assertEqual(case(), synthesize(read("bench/specs/development/ridge.json")))
        d = read("bench/specs/development/sense.json")
        d["replace"]["C999"] = [1e-8]
        with self.assertRaises(ValueError):
            synthesize(d)


class Physics(unittest.TestCase):
    def test_simple_transfer(self):
        net = [["R1", "in", "out", 1000], ["C1", "out", "0", 1e-6]]
        model = Response.from_net(net)
        for h in (100, 123, 1000, 50000):
            value = 1 / (1 + 2j * math.pi * h * 1e-3)
            self.assertAlmostEqual(abs(value), model.gain(h), 13)
            self.assertAlmostEqual(abs(value - voltage(net, h)), 0, 13)

    def test_random_graph_sweeps(self):
        rng = random.Random(39872)
        for _ in range(36):
            net = []
            for j, (a, b) in enumerate(
                [
                    ("in", "a"),
                    ("a", "0"),
                    ("a", "b"),
                    ("b", "0"),
                    ("out", "0"),
                    ("b", "out"),
                    ("a", "out"),
                    ("in", "b"),
                ]
            ):
                k = rng.choice("RRCL")
                net.append(
                    [k + str(j), a, b, {"C": 1e-8, "R": 1500, "L": 0.02}[k] * rng.uniform(0.2, 3)]
                )
            model = Response.from_net(net)
            b = Band("main", 500, 940, 0.1, 0.95)
            runs, _ = model.partition(b, 0.01)
            self.assertEqual(sum(v - u + 1 for u, v, _ in runs), 441)
            for a, c, state in runs:
                for h in range(a, c + 1):
                    g = abs(voltage(net, h))
                    self.assertAlmostEqual(g, model.gain(h), 8)
                    self.assertEqual(state, decision(b, g, 0.01))

    def test_narrow_failure_between_log_samples(self):
        # Only a handful of 1 Hz points are inside this idealized resonant notch.
        center = 17423
        net = [
            ["R1", "in", "out", 0.5],
            ["R2", "out", "0", 10000],
            ["L1", "out", "a", 0.1],
            ["C1", "a", "b", 1 / (0.1 * (math.tau * center) ** 2)],
            ["R3", "b", "0", 0.10],
        ]
        model = Response.from_net(net)
        b = Band("pass", 1000, 42000, 0.90, 1.05)
        runs, visits = model.partition(b, 0.01)
        failures = [(a, c) for a, c, v in runs if v == "fail"]
        self.assertTrue(any(a <= center <= c for a, c in failures))
        self.assertLess(sum(c - a + 1 for a, c in failures), 10)
        self.assertLess(visits, 200)
        self.assertTrue(
            all(decision(b, model.gain(h), 0.01) == "pass" for h in range(1000, 42001, 50))
        )

    def test_boundary_equal(self):
        model = Response.from_net([["R1", "in", "out", 100], ["R2", "out", "0", 100]])
        b = Band("band", 100, 200, 0.625, 1)
        self.assertEqual(model.partition(b, 0.125)[0], [[100, 200, "uncertain"]])
        self.assertEqual(model.partition(b, 0.124)[0], [[100, 200, "fail"]])

    def test_legacy_blocks(self):
        d = shortcase()
        d["spec"]["legacy"] = [dict(hz=17696, recipe="quick")]
        report = analyze(d)
        self.assertEqual(report["builds"][DEMO]["status"], "legacy_failure")
        self.assertFalse(report["suite"]["added"])

    def test_one_hertz_minimality(self):
        d = shortcase()
        r = analyze(d)
        s, ref, nets = load_case(d)
        k = r["builds"][DEMO]
        w = k["witness"]
        self.assertEqual((w["hz"], w["recipe"]), (18689, "quick"))
        self.assertEqual(k["cheaper_excluded"], 23309)
        self.assertEqual(replay(d, initial(d), nets[DEMO])["verdict"], "pass")
        self.assertEqual(replay(d, r["suite"], nets[DEMO])["verdict"], "fail")
        self.assertEqual(replay(d, r["suite"], ref)["verdict"], "pass")
        b = s.band(w["hz"])
        self.assertEqual(decision(b, abs(voltage(nets[DEMO], 18690)), 0.012), "uncertain")
        wrong = deepcopy(d)
        wrong["spec"]["bands"][0]["minimum"] = 0.90
        with self.assertRaises(ValueError):
            replay(wrong, r["suite"], ref)
        self.assertIn("ac lin 1 1000 1000", spice(ref, s.legacy))

    def test_nonconforming_reference_blocked(self):
        d = shortcase()
        d["reference"] = d["builds"][DEMO]
        with self.assertRaisesRegex(ValueError, "reference"):
            analyze(d)

    def test_cost_monotone(self):
        s, _, _ = load_case(case())
        for r in s.recipes:
            costs = [s.cost(Tone(h, r.name)) for h in range(1000, 42001)]
            self.assertEqual(costs, sorted(costs, reverse=True))

    def test_cover_exhaustive_oracle(self):
        rng = random.Random(7)
        s, _, _ = load_case(case())
        for _ in range(60):
            choices = {
                rng.randint(1, 63): Tone(rng.randint(1001, 41999), rng.choice(s.recipes).name)
                for _ in range(10)
            }
            p, selected, _ = cover(s, choices)

            def union(ms):
                m = 0
                for a in ms:
                    m |= a
                return m

            target = union(choices)
            best = min(
                sum(s.cost(choices[m]) for m in subset)
                for k in range(1, len(choices) + 1)
                for subset in itertools.combinations(choices, k)
                if union(subset) == target
            )
            self.assertEqual(best, p)
            self.assertEqual(sum(map(s.cost, selected)), p)


class History(unittest.TestCase):
    def test_append_replay_and_pin(self):
        d = shortcase()
        with tmp() as folder:
            first = strengthen(folder, d)
            again = strengthen(folder, d, first["head"])
            self.assertFalse(again["changed"])
            second = strengthen(folder, case(), first["head"])
            self.assertTrue(second["changed"])
            self.assertEqual(second["suite"]["added"][:1], first["suite"]["added"])
            self.assertEqual(inspect(folder, deep=True)["generation"], 2)
            with self.assertRaises(ValueError):
                inspect(folder, expected=first["head"])
            firstfile = Path(folder) / "00000001.json"
            firstfile.write_text(firstfile.read_text().replace('"quick"', '"fine"'))
            with self.assertRaises(ValueError):
                inspect(folder)

    def test_interrupt_before_commit(self):
        with tmp() as folder:
            with patch("nullbench.journal.os.link", side_effect=OSError("stopped")):
                with self.assertRaises(OSError):
                    strengthen(folder, shortcase())
            self.assertIsNone(inspect(folder))
            self.assertFalse(list(Path(folder).iterdir()))
            self.assertTrue(strengthen(folder, shortcase())["changed"])

    def test_pending_and_stale(self):
        with tmp() as folder:
            Path(folder, ".pending-interrupt").write_text("unfinished")
            with self.assertRaises(ValueError):
                strengthen(folder, shortcase(), "old")
            self.assertTrue(strengthen(folder, shortcase())["changed"])
            self.assertEqual(Path(folder, ".pending-interrupt").read_text(), "unfinished")

    def test_no_action_on_controls(self):
        d = shortcase()
        del d["builds"][DEMO]
        with tmp() as folder:
            self.assertFalse(strengthen(folder, d)["changed"])
            self.assertIsNone(inspect(folder))
