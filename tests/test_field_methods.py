"""Independent checks on the signal, charge and cost calculations."""

from __future__ import annotations

import itertools
import random
import unittest
from fractions import Fraction

from nullbench.model import read
from tools import field_agent as agent
from tools import field_calendar as schedule
from tools import field_cell as cell
from tools import field_pair as pair
from tools import field_ratio as ratio
from tools import field_sparse as sparse
from tools import field_twin as twin
from tools import field_watch as watch
from tools.field_budget import curve
from tools.field_source import ROOT


class ChargeProof(unittest.TestCase):
    def event(self, k):
        return sparse.Event(
            tuple([0, 10000, 40000] + [40000 + 36000 * j for j in range(1, k + 1)]), 1, 2, 2689999
        )

    def test_every_subset(self):
        rng = random.Random(93117)
        successes = 0
        for k in range(1, 8):
            event = self.event(k)
            for _ in range(8):
                x = [0, 2000100, 1997500] + [rng.randint(1920000, 2070000) for _ in range(k)]
                limit = round((event.time[-1] / 1800) * rng.uniform(0.99, 1.05))
                s = sparse.Contract(limit, 2)
                offers = [
                    min(
                        sparse.apply(s, event, x, combo)["upper_uah"]
                        for combo in itertools.combinations(range(3, k + 3), size)
                    )
                    for size in range(k + 1)
                ]
                best = next((i for i, v in enumerate(offers) if v < 1000 * limit), None)
                proposal = sparse.plan(s, event, x)
                self.assertEqual(offers, curve(event, x, s)[0])
                self.assertEqual(proposal["samples"] if proposal["reject"] else None, best)
                if best:
                    successes += 1
                    self.assertEqual(proposal["best_shorter_uah"], offers[best - 1])
        self.assertGreater(successes, 8)

    def test_no_unknown_read(self):
        class Meter:
            def __len__(self):
                return 8

            def __getitem__(self, i):
                if i not in (1, 2, 5):
                    raise AssertionError("unpaid current")
                return 2000000

        v = sparse.apply(sparse.Contract(1400, 2), self.event(5), Meter(), [5])
        self.assertEqual(v["samples"], 1)
        self.assertTrue(v["reject"])

    def test_crossing_strict_and_no_replacement(self):
        c = sparse.Contract(1400, 2)
        with self.assertRaises(ValueError):
            sparse.Event((0, 10000, 40000, 45000), 1, 2, 2695000).validate(c)
        with self.assertRaises(ValueError):
            sparse.apply(c, self.event(3), [2000000] * 6, [4, 4])
        with self.assertRaises(ValueError):
            sparse.estimate(c, self.event(3), {1: 2000000})
        with self.assertRaises(ValueError):
            sparse.checked_reading(c, 1000000)

    def test_one_tick_and_outward_rounding(self):
        spec = sparse.Contract(100, 2)
        self.assertEqual(spec.upper(1), 1)
        self.assertEqual(spec.upper(2 * 3600000), 2)
        for n in [37, 1440, 12599472]:
            exact = Fraction(2 * n * 2000000 * 10005, 2 * 3600000 * 10000)
            estimate = spec.upper(2 * n * 2000000)
            self.assertTrue(estimate >= exact > estimate - 1)

    def test_original_screen(self):
        t = cell.Trace(
            1,
            24,
            2,
            True,
            (0, 10000, 20000, 40000, 65000),
            (4200000, 3800000, 3730000, 3600000, 2650000),
            (0, 2000000, 2000000, 2000000, 2000000),
        )
        self.assertEqual(cell.screen(t), 3)
        self.assertEqual(cell.point(t, 1400)["verdict"], "fail")
        t = cell.Trace(1, 24, 2, False, t.time, t.volts, t.current)
        self.assertEqual(cell.point(t, 1400)["verdict"], "hold")

    def test_frozen_close_case(self):
        r = read(ROOT / "cell/budget.json")["curves"]["B0006"]["127"]
        self.assertEqual(r[26:28], [1400160, 1399973])
        self.assertEqual(len(r) - 1, 251)
        self.assertTrue(all(v >= 1400000 for v in r[:27]))


class Exposure(unittest.TestCase):
    def test_rms_outward(self):
        for n in twin.LENGTHS:
            for h in (False, True):
                ref = 123456789101
                q = 267138999
                ppm = twin.factor(q, n, ref, h)
                top = 103 if h else 97
                exact = Fraction(q, ref) * Fraction(twin.FULL * top * 10**6, n * (200 - top)) ** 2
                self.assertTrue(
                    (ppm - 1) ** 2 < exact <= ppm**2 if h else ppm**2 <= exact < (ppm + 1) ** 2
                )

    def test_no_qualifying_on_tie(self):
        bounds = [[1000000, 1200000] for _ in range(4)]
        bounds[1] = [1500000, 1500000]
        self.assertEqual(twin.margin(bounds, 2, [1, 3]), 0)
        bounds[1][0] += 1
        self.assertGreater(twin.margin(bounds, 2, [1, 3]), 0)
        with self.assertRaises(ValueError):
            twin.margin(bounds, 2, [1, 2])

    def test_constant_time_arithmetic(self):
        self.assertEqual(twin.variance([-1, 0, 1]), 6)
        self.assertEqual(twin.variance([0] * 614), 0)
        self.assertEqual(twin.variance([32000, -32000] * (twin.FULL // 2)), twin.FULL**2 * 32000**2)

    def test_moving_window_is_exhaustive(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy optional for rolling-window adapter")
        x = np.asarray([[v, (v + 1) * 2, 7, -15, 27, 17, 32] for v in range(4)], dtype=np.int64)
        for n in range(1, 8):
            table = twin.ranges(x, n)
            for i, row in enumerate(x.tolist()):
                energies = [twin.variance(row[j : j + n]) for j in range(8 - n)]
                self.assertEqual(table[i], (min(energies), max(energies)))

    def test_neighboring_interference(self):
        self.assertFalse(watch.proof([6, 5, 0, 1], 1))
        self.assertTrue(watch.proof([6, 4, 0, 1], 1))
        self.assertFalse(watch.proof([3, 0, 0, 0], 1))
        self.assertFalse(watch.enough([[6, 4, 0, 1], [4, 3, 3, 1], [3, 0, 1, 0]], 1))
        self.assertEqual(len(watch.schedule()), 879)

    def test_gain_and_lead_cancellation(self):
        for hi, lo in itertools.combinations(range(33), 2):
            for axis in ("real", "quadrature"):
                p = pair.Projection(hi, lo, axis, 1)
                original = p.value(-726238, 900742)
                a, b = (1, 1) if axis == "real" else (pair.GRID[hi], pair.GRID[lo])
                self.assertEqual(p.value(-726238 + 37 * a, 900742 + 37 * b), original)

    def test_median_reference_envelope(self):
        s = pair.Projection(0, 1, "real", 1)
        b = s.radius // 2
        for middle in (-20 * b, 20 * b):
            for value in (middle, middle + 3 * b, middle + 100 * b):
                lo, hi = ratio.normalize(s, middle, value)
                for x, y in itertools.product((-b, b), repeat=2):
                    actual = 1000000 * Fraction(max(0, value + x - middle - y), abs(middle + y))
                    self.assertTrue(lo <= actual <= hi)

    def test_no_spectrum_lookahead(self):
        p = read(ROOT / "pair/pilot.json")["plans"]["fast"]

        def records():
            yield from [(0, 0)] * 5
            yield from [(0, 1500000)] * 3
            raise AssertionError("read after first alarm")

        self.assertEqual(pair.apply_plan(p, records())["at"], 7)
        self.assertEqual(pair.apply_plan(p, [(0, 0)] * 20)["at"], None)

    def test_followups_cannot_include_anchor(self):
        decision = {"at": 7}
        q = [4000000] * 7 + [3000000] * 4
        self.assertEqual(pair.verify(decision, q, list(range(11)))["status"], "confirmed")
        self.assertEqual(pair.verify(decision, q, list(range(10)) + [11])["status"], "incomplete")
        q[10] = 4000000
        self.assertEqual(pair.verify(decision, q, list(range(11)))["status"], "unconfirmed")


class Calendar(unittest.TestCase):
    def test_compare_every_three_visit_schedule(self):
        rng = random.Random(612)
        for _ in range(14):
            cases = [
                dict(
                    margins=[
                        [1, 1, rng.choice((-1, -1, 1)), rng.choice([1] * 8 + [0])]
                        for _ in range(rng.randrange(7, 17))
                    ]
                )
                for i in range(5)
            ]
            bounds = schedule.optimize(cases, 9, window=5)
            best = early = 0
            for k in (1, 2, 3):
                for plan in itertools.combinations(range(-1, 17), k):
                    if any(y - x < 3 for x, y in zip(plan, plan[1:])):
                        continue
                    timely = score = charge = 0
                    for c in cases:
                        rows = c["margins"]
                        for t in plan:
                            if t >= len(rows):
                                break
                            charge += 1
                            nxt = rows[t + 1 : t + 4]
                            if len(nxt) == 3 and all(r[2] < 0 and r[3] for r in nxt):
                                when = next(
                                    i
                                    for i in range(len(rows) - 2)
                                    if max(r[2] for r in rows[i : i + 3]) < 0
                                )
                                score += 1
                                timely += t + 3 - when <= 5
                                break
                    if charge <= 9:
                        best = max(best, score)
                        early = max(early, timely)
            self.assertEqual(best, bounds["best"]["confirmed"])
            self.assertEqual(early, bounds["timely"]["timely"])

    def test_no_feedback_before_payment(self):
        trace = []

        def chooser(msg):
            trace.append(msg)
            self.assertFalse(set(msg) & {"cell", "next_uah", "length", "group", "remaining_visits"})
            return agent.builtin("feedback", msg)

        sample = [[1, 1, 1, 1] for i in range(40)]
        result = agent.play(
            dict(cell="X", group="hidden", margins=sample), {"fast": [1, 1]}, chooser
        )
        self.assertEqual(result["outcome"], "unnecessary")
        self.assertEqual(len(result["tests"]), 3)
        self.assertTrue(all("bins" not in o for o in trace[:4]))
        self.assertEqual(trace[4]["visit"], 10)
        self.assertEqual(trace[5]["visit"], 15)
        self.assertEqual(trace[5]["positive_run"], 1)

    def test_replay_tamper(self):
        dataset = read(ROOT / "episodes.json")
        models = read(ROOT / "pair/pilot.json")["plans"]
        r = agent.benchmark(dataset, models, 247, lambda msg: agent.builtin("feedback", msg))
        self.assertEqual(agent.replay(dataset, models, r)["summary"]["totals"]["confirmed"], 12)
        r["cases"][0]["outcome"] = "altered"
        with self.assertRaises(ValueError):
            agent.replay(dataset, models, r)

    def test_action_boundaries(self):
        for payload in (
            {"order": 1},
            {"stop": False},
            {"order": True},
            {"stop": True, "order": False},
        ):
            with self.assertRaises(ValueError):
                agent.check_action(dict(stage="scan", positive_run=2), payload)
        for n in (-1, "5", True, 97):
            with self.assertRaises(ValueError):
                agent.check_action({"stage": "follow"}, {"skip": n})
