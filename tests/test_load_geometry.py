"""Cross-check rational decisions against independent physical realizations."""

from __future__ import annotations

import copy
import math
import random
import unittest
from fractions import Fraction as Q

from nullbench.model import voltage
from tools.load_cases import (
    assess,
    decimal,
    demo,
    divider,
    fixture,
    hidden,
    loaded,
    retention,
    sample,
    series,
)
from tools.load_closure import gradient, pairs, project, relation
from tools.load_drift import check_receipt, cover, independent_price, programs
from tools.load_geometry import C, Disk, Load, Triple, impedance, lower, upper
from tools.load_plan import ROLES, Case, Line, parse, plan, target, validate_evidence
from tools.load_rf import bracket, coeff, excluded, quad
from tools.load_scout import suggest
from tools.load_seek import clip, seek, worst_den_sq
from tools.load_session import session, update


class Geometry(unittest.TestCase):
    def test_rounding(self):
        for x in (Q(0), Q(1, 10**55), Q(5, 3), Q(25, 4), Q(10**48 + 5, 17)):
            self.assertLessEqual(lower(x) ** 2, x)
            self.assertGreaterEqual(upper(x) ** 2, x)
            self.assertLessEqual(upper(x) - lower(x), Q(1, 10**24))

    def test_cross_ratio_and_perturbations(self):
        x = [C(Q(k), Q(k * k, 5)) for k in range(1, 6)]
        y = [(C(2, 1) * z + C(4, -1)) / (C(1, 2) * z + 5) for z in x]
        a, b = coeff(x)
        self.assertEqual(project(a, b, y[:3]), y[3])
        self.assertEqual(relation(a, b, y[:4]), C(0))
        self.assertEqual(bracket(x, y), (0, 0))
        v = [C(Q(i + 1, 1200), Q(i + 2, 2000)) for i in range(5)]
        u = [s + t for s, t in zip(y, v)]
        self.assertEqual(
            relation(a, b, u[:4]),
            sum(g * d for g, d in zip(gradient(a, b, y[:4]), v))
            + sum(c * v[i] * v[j] for i, j, c in pairs(a, b)),
        )
        lo, hi = bracket(x, u)
        self.assertLessEqual(lo, hi)
        self.assertLessEqual(lo, math.ceil(max(abs(complex(t)) for t in v) * 1e6))
        self.assertLessEqual(excluded(u, quad(x, (0, 1, 2, 3))), lo)

    def test_degenerate(self):
        a, b = Load(100, 0), Load(200, 0)

        def port(*m):
            return Triple(a, b, tuple(Disk(C(Q(i, 1000)), Q(1, 10000)) for i in m))

        for m in [(500, 400, 400), (500, 500, 499), (500, 300, 480)]:
            self.assertTrue(port(*m).reason)
        with self.assertRaises(ValueError):
            port(500, 300, 480).test("dut", Load(150, 1), Q(1, 2))

    def test_random_circle_against_realizations(self):
        g = random.Random(5827)
        counts = {"blocked": 0, "proved": 0}
        for _ in range(40):
            a, b = Load(4050, g.randint(0, 1200)), Load(11300, g.randint(0, 1200))
            true = complex(g.randint(220, 920), g.randint(-1400, 1400))
            factor = complex(0.51, g.uniform(-0.3, 0.3))
            m = [factor * (r / (r + true) if r else 1) + 0.048j for r in (0, a.ohm, b.ohm)]
            t = Triple(
                a, b, tuple(Disk(C(Q(decimal(z.real)), Q(decimal(z.imag))), Q(1, 70000)) for z in m)
            )
            self.assertIsNone(t.reason)
            for role in ROLES:
                bd = t.test(role, Load(g.randint(900, 5500), g.randint(200, 12000)), Q(85, 100))
                proof = bd.solve()
                verdict = bd.check(proof)
                counts[verdict] += 1
                if verdict == "blocked":
                    y = bd.witness(proof)
                    z = complex(impedance(bd.a, bd.b, y))
                    o, u, w = map(complex, y)
                    # Build a literal passive series element and recover the
                    # fitted complex leakage on all three settings.
                    angle = math.tau * 8000
                    elems = [("R", z.real / 2)]
                    if z.imag > 1e-6:
                        elems.append(("L", z.imag / angle))
                    if z.imag < -1e-6:
                        elems.append(("C", -1 / (z.imag * angle)))
                    n = divider(z.real / 2)
                    for elem in elems:
                        n = series(n, [elem])
                    transfer = voltage(loaded(n, float(bd.a)), 8000)
                    gain = (u - o) / (transfer - 0.5)
                    residual = o - 0.5 * gain
                    self.assertAlmostEqual(
                        abs(gain * voltage(loaded(n, float(bd.b)), 8000) + residual - w), 0, 8
                    )
                    r = retention(n, 8000, float(bd.r))
                    self.assertTrue(r >= 0.85 - 1e-8 if role == "dut" else r <= 0.85 + 1e-8)
                else:
                    for _ in range(48):
                        o, v, w = (
                            complex(z) + float(r) * complex(math.cos(t), math.sin(t))
                            for z, r, t in zip(
                                bd.triple.m,
                                bd.triple.u,
                                [g.uniform(-math.pi, math.pi) for _ in range(3)],
                            )
                        )
                        ra = float(g.choice([a.low, a.high]))
                        rb = float(g.choice([b.low, b.high]))
                        z = (o - v) * (rb - ra) / (w - v) - rb
                        r = float(bd.r)
                        self.assertTrue(
                            abs(r / (r + z)) < 0.85 if role == "dut" else abs(r / (r + z)) > 0.85
                        )
        self.assertTrue(min(counts.values()) > 20)


class Experiment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.raw, cls.pair = demo()
        cls.case = parse(cls.spec, cls.raw)
        cls.report = plan(cls.case)

    def test_menu_and_nearest_integer(self):
        p = self.report
        self.assertEqual(
            p["action"],
            dict(hz=2000, recipe="quick", ohm=2400, cost_us=728236, minimum_proved=True),
        )
        self.assertEqual([r["band_ohm"] for r in p["intervals"]], [[1702, 2650], [1495, 2946]])
        self.assertTrue(all(v["status"] == "blocked" for v in p["offers"][:4]))
        validate_evidence(self.case, p)
        for interval in p["intervals"]:
            recipe = next(x for x in self.spec["recipes"] if x["id"] == interval["recipe"])
            for role in ROLES:
                end = interval[role]
                self.assertEqual(end["status"], "full")
                b = end["outside"]["proof"]
                self.assertTrue(b["joint"])
                self.assertEqual(b["by"], "contact")
                line = Line(self.case, 2000, recipe)
                bd = line.boundary(role, end["outside"]["ohm"], b["omit"])
                self.assertTrue(bd.check(b) == "blocked")
                z = complex(impedance(bd.a, bd.b, bd.witness(b)))
                self.assertAlmostEqual(
                    abs(float(bd.r) / (float(bd.r) + z)), float(target(self.spec, recipe, role)), 13
                )

    def test_tamper(self):
        for edit in (
            lambda p: p["offers"].pop(0),
            lambda p: p["offers"][0].update(cost_us=1),
            lambda p: p["intervals"][0]["dut"]["outside"].update(ohm=2652),
            lambda p: p["intervals"][0]["dut"]["outside"]["proof"].update(t=0),
            lambda p: p["offers"][0]["proofs"]["control"].update(joint=False),
            lambda p: p["action"].update(ohm=2500),
        ):
            p = copy.deepcopy(self.report)
            edit(p)
            with self.assertRaises(ValueError):
                validate_evidence(self.case, p)

    def test_drift_and_uncertainty_hold(self):
        def modify(state, shift=0, radius=None):
            rows = dict(self.case.readings)
            k = 2000, "dut", state
            rows[k] = Disk(rows[k].value + shift, radius or rows[k].radius)
            return Case(self.spec, rows)

        for c, reason in (
            (modify("check", Q(1, 100)), "fixture-hold"),
            (modify("open", Q(1, 10)), "legacy-hold"),
            (modify("a", radius=Q(1, 250)), "unresolved"),
        ):
            r = plan(c)
            self.assertEqual(r["status"], reason)
            self.assertIsNone(r["action"])
            validate_evidence(c, r)

    def test_raw_contract(self):
        for s in (
            self.raw.replace("0.500", "nan", 1),
            self.raw + self.raw.splitlines()[1],
            self.raw.replace("dut,check", "dut,unknown"),
            self.raw.replace("2000", "02000", 1),
        ):
            with self.assertRaises(ValueError):
                parse(self.spec, s)
        for change in (
            dict(ppm=True),
            dict(hz=[2000, 2000]),
            dict(hz=[2000, 3000]),
            dict(source_mvpp=500),
            dict(minimum_ppm=999999),
            dict(recipe="bad"),
        ):
            with self.assertRaises(ValueError):
                parse({**self.spec, **change}, self.raw)


class Forecast(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s, cls.raw, cls.pair, cls.d = hidden()
        cls.case = parse(cls.s, cls.raw)
        cls.forecast = seek(cls.case, cls.d)

    def test_conditional(self):
        f = self.forecast
        self.assertEqual(plan(self.case, frontiers=False)["status"], "no-separation")
        self.assertEqual(f["outer"]["resonance_hz"], [14037, 14237])
        self.assertEqual(f["action"], dict(recipe="quick", ohm=3000, hz=14195, cost_us=423868))
        self.assertEqual((f["certified"], f["settings"]), (5240, 377958))
        assess(self.s, self.pair, f["action"])
        self.assertGreater(min(retention(self.pair["dut"], h, 1293.5) for h in self.s["hz"]), 0.86)
        self.assertEqual(suggest(self.case, self.d)["hz"], 14137)
        self.assertEqual(
            seek(self.case, {**self.d, "control_cap_ohm": 50})["status"], "model-conflict"
        )

    def test_two_modes(self):
        w = math.tau * 23254
        pair = {
            **self.pair,
            "dut": series(
                self.pair["dut"], [("R", 580), ("L", 580 / (w * 15)), ("C", 15 / (w * 580))]
            ),
        }
        s = {**self.s, "menu": self.s["menu"][1:]}
        raw = sample(s, pair, fixture, radius=1e-6)
        c = parse(s, raw)
        self.assertEqual(seek(c, self.d)["status"], "model-conflict")
        h = suggest(c, self.d)
        self.assertEqual(h["fit_order"], 4)
        extra = sample({**self.s, "hz": [h["hz"]]}, pair, fixture, radius=1e-6)
        trial = session(c, self.d, extra)
        self.assertEqual(trial["program"]["basis"], "measured-follow-up")
        self.assertEqual(trial["measurement"]["result"]["legacy"], [])
        self.assertEqual(len(trial["report"]["legacy"]), 24)
        self.assertEqual(plan(parse({**s, "hz": [h["hz"]]}, extra))["status"], "legacy-hold")
        assess(self.s, pair, trial["measurement"]["result"]["action"])
        with self.assertRaises(ValueError):
            update(c, self.d, raw)

    def test_clip_and_nuisance(self):
        points = [(Q(-1), Q(-1)), (Q(1), Q(-1)), (Q(1), Q(1)), (Q(-1), Q(1))]
        subset = clip(points, lambda a, b: a - 1)
        self.assertEqual(len(subset), 2)
        self.assertEqual(clip(subset, lambda a, b: b - 1), [(1, 1)])
        for t in (-42, -7, 0, 5, 40):
            z = 1 / complex(0.015, t / 1000)
            for cap in (1, 8, 55):
                ref = min(abs(135 + z + 1j * k / 10) ** 2 for k in range(-10 * cap, 10 * cap + 1))
                value = float(worst_den_sq(Q(135), cap, Q(15, 1000), Q(t, 1000)))
                self.assertLessEqual(value, ref + 1e-8)
                self.assertLess(ref - value, 0.003)

    def test_cover(self):
        r = cover(self.case, self.d, 40000)
        self.assertEqual((len(r["tests"]), r["cost_us"]), (2, 869892))
        self.assertEqual([v["hz"] for v in r["tests"]], [13861, 14432])
        self.assertTrue(all(not v["armed"] for v in programs(self.case, self.d, r)))
        self.assertEqual(cover(self.case, self.d, 40000, cap=1)["status"], "budget")
        for k in range(41):
            shift = 0.96 + 0.002 * k
            self.assertTrue(
                any(
                    all(
                        retention(self.pair["dut"], (t["hz"] + dh) / shift, t["ohm"] * 1.005)
                        < 0.836
                        for dh in (-0.05, 0.05)
                    )
                    for t in r["tests"]
                )
            )
        cheap = copy.deepcopy(r)
        cheap["lower"].pop()
        with self.assertRaises(ValueError):
            check_receipt(cheap, self.s, self.d, self.forecast)

    def test_independent_price(self):
        # Compact band with every command explicitly enumerated.
        s = {**self.s, "hz": [14101, 14245]}
        d = {**self.d, "low_hz": 13920, "high_hz": 14365}
        c = parse(s, sample(s, self.pair, fixture, radius=1e-6))
        f = seek(c, d)
        for span in (0, 30000, 70000):
            p = cover(c, d, span)
            self.assertEqual(p["cost_us"], independent_price(s, d, f, span)[0])
