"""Independent electrical and geometric checks of the inverse model."""

from __future__ import annotations

import itertools
import random
import unittest
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path

from nullbench.model import Band, decision, digest, read, voltage
from tools import precision
from tools.fixed_trace import plan, verify
from tools.inverse import compatible, enclose, links, restrict
from tools.next_probe import context, grade
from tools.trace_audit import verify_points
from tools.trace_cases import demo, issue, ridge
from tools.trace_explain import aliases, disjoint, indistinguishable, residuals
from tools.trace_io import append, recommended


class Electrical(unittest.TestCase):
    def test_every_placement_matches_stamped_voltages(self):
        count = 0
        for path in sorted(Path("bench/specs").glob("*/*.json")):
            ref = read(path)["reference"]
            for link in links(ref):
                count += 1
                region = link.region([[90, 150], [0.006, 0.036], [1e-9, 2e-8]])
                pt = region.center()
                network = link.network(ref, pt)
                transfer = link.response(pt)
                observations = []
                for hz in (350, 7801, 34500, 92000):
                    expected = voltage(network, hz)
                    expected_base = voltage(ref, hz)
                    z = complex(*map(float, link.at(pt, hz)))
                    self.assertLess(abs(z - expected), 1e-9)
                    self.assertLess(
                        abs(complex(*map(float, link.at(None, hz))) - expected_base), 1e-9
                    )
                    self.assertLess(abs(transfer.gain(hz) - abs(z)), 1e-9)
                    x, y = link.at(pt, hz)
                    edge = link.observation(hz, x + F(3, 500), y - F(4, 500), F(5, 500))
                    self.assertEqual(edge.residual(pt), 0)
                    observations.append(
                        link.observation(hz, round(z.real, 9), round(z.imag, 9), 0.00001)
                    )
                retained = enclose(region, observations)
                self.assertIsNotNone(retained)
                self.assertTrue(compatible(pt, observations))
                for (lo, hi), p in zip(retained.bounds(), pt):
                    self.assertLessEqual(lo, p)
                    self.assertLessEqual(p, hi)
        self.assertEqual(count, 162)

    def test_quadratic_projection_keeps_boundary_points(self):
        gen = random.Random(7899)
        for _ in range(200):
            a, b, c = [gen.randint(-16, 16) for _ in range(3)]
            lo, hi = map(F, sorted(gen.sample(range(-20, 21), 2)))
            h = restrict(a, b, c, (lo, hi))
            for i in range(41):
                x = lo + (hi - lo) * i / 40
                if a * x * x + b * x + c <= 0:
                    self.assertIsNotNone(h)
                    self.assertTrue(h[0] <= x <= h[1])
        self.assertEqual(restrict(1, -6, 9, (F(-5), F(9))), (3, 3))
        self.assertEqual(restrict(-1, 0, 1, (F(-5), F(5))), (-5, 5))
        self.assertIsNone(restrict(1, 0, 1, (F(-5), F(5))))

    def test_rectangular_domains_and_disks(self):
        ref = ridge()[0]["reference"]
        for kind in ("series", "link"):
            link = next(links(ref, kind))
            for bounds in (
                [[20, 20], [0.002, 0.002], [1e-8, 1e-8]],
                [[0.1, 90], [0.001, 0.03], [2e-8, 2e-8]],
            ):
                region = link.region(bounds)
                for point in itertools.product(*region.bounds()):
                    tests = []
                    for h in (1331, 5500, 19601):
                        x, y = link.at(point, h)
                        tests.append(
                            link.observation(h, x - F(3, 5000), y + F(4, 5000), F(5, 5000))
                        )
                    box = enclose(region, tests)
                    self.assertIsNotNone(box)
                    self.assertTrue(all(lo <= x <= hi for (lo, hi), x in zip(box.bounds(), point)))

    def test_one_ulp_display_only(self):
        import math

        from tools.crossing import population, transfer
        from tools.crossing_bank import replay_index

        name = "p304-470-680"
        gain = abs(transfer(dict(population())[name], 1000))
        row = dict(minimum=0.70, maximum=0.89, guard=0.004, gain=gain, verdict="pass")
        stored = {"records": {name: dict(supplemental_1khz=row, plans={"one": "exact"})}}
        computed = deepcopy(stored)
        x = computed["records"][name]["supplemental_1khz"]
        x["gain"] = math.nextafter(gain, 0)
        self.assertIs(replay_index(computed, stored, digest(stored)), stored)
        with self.assertRaises(ValueError):
            replay_index(stored, computed, digest(stored))
        x["gain"] = math.nextafter(x["gain"], 0)
        with self.assertRaises(ValueError):
            replay_index(computed, stored, digest(stored))
        x["gain"] = math.nextafter(gain, 0)
        x["verdict"] = "fail"
        with self.assertRaises(ValueError):
            replay_index(computed, stored, digest(stored))
        x["verdict"] = "pass"
        computed["records"][name]["plans"]["one"] = "changed"
        with self.assertRaises(ValueError):
            replay_index(computed, stored, digest(stored))

    def test_gain_interval_boundaries(self):
        b = Band("a", 1200, 4000, 0.93, 1.04)
        for value, outcome in [
            (".917", "fail"),
            (".918", "uncertain"),
            (".942", "pass"),
            ("1.028", "pass"),
            ("1.052", "uncertain"),
            ("1.053", "fail"),
        ]:
            self.assertEqual(grade(b, F(value), F(0), F(".012")), outcome)
        self.assertEqual(grade(Band("b", 400, 600, 0, 0.1), F(0), F(0), F(".1")), "pass")

    def test_identical_arms(self):
        parent, unit = ridge()
        parent["reference"] = [
            ["R1", "in", "x", 33],
            ["R2", "x", "out", 35],
            ["R3", "in", "y", 33],
            ["R4", "y", "out", 35],
            ["R5", "out", "0", 2000],
        ]
        choices = {l.name: l for l in links(parent["reference"])}
        self.assertTrue(indistinguishable(choices["series:R1"], choices["series:R3"]))
        self.assertTrue(indistinguishable(choices["link:0,x"], choices["link:0,y"]))
        self.assertFalse(indistinguishable(choices["link:0,x"], choices["link:in,x"]))
        data = issue(parent, parent["reference"], 0.0004, 4873)
        p = plan(data)
        verify(data, p)
        self.assertTrue(p["nominal_compatible"])
        self.assertTrue(any({"link:0,x", "link:0,y"} <= set(group) for group in aliases(data, p)))
        self.assertNotIn(p["role"], ("guaranteed", "sequence"))


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = demo()
        cls.p = plan(cls.base)

    def test_two_frequencies_certified(self):
        p = self.p
        verify(self.base, p)
        self.assertEqual(p["status"], "no_single")
        self.assertEqual(p["fixed"]["status"], "optimal")
        self.assertEqual(p["fixed"]["lower_us"], 178428)
        self.assertEqual(p["fixed"]["cost_us"], 178428)
        self.assertEqual([t.hz for t in recommended(p)], [16000, 15886])
        self.assertEqual(disjoint(self.base, p), [1, 2])
        self.assertLess(verify_points(self.base, p), 1e-8)
        self.assertEqual([x["site"] for x in p["remaining"]], ["link:0,out"])
        for row in self.base["readings"]:
            z = voltage(ridge()[1], row["hz"])
            self.assertLessEqual(abs(z - complex(row["real"], row["imag"])), 0.00025)

    def test_measurement_driven_update(self):
        proposed = recommended(self.p)
        additions = []
        for t in proposed:
            z = voltage(ridge()[1], t.hz)
            additions.append(dict(**t.to_dict(), real=z.real, imag=z.imag, radius=0.012))
        data = append(self.base, self.p, additions[:1])
        self.assertEqual(context(data)[3][-1][-1], "uncertain")
        self.assertEqual(len(self.base["readings"]), 8)
        update = append(self.base, self.p, additions)
        p = plan(update)
        self.assertEqual(p["role"], "retest")
        self.assertEqual(p["action"]["hz"], 15886)
        verify(update, p)
        with self.assertRaises(ValueError):
            append(self.base, self.p, additions[::-1])

    def test_corrupt_certificates_rejected(self):
        patches = [
            ("fixed", "lower_us", 1),
            ("fixed", "cost_us", 0),
            ("fixed", "status", "bounded"),
            ("cuts", 0, "values", 0, "0"),
            ("grades", 3, "uncertain"),
            ("action", "hz", 14001),
            ("remaining", 0, "resonance_hz", 0, 1),
            ("cuts", 0, "forced", "quick", []),
        ]
        for *key, value in patches:
            with self.subTest(path=key):
                p = deepcopy(self.p)
                current = p
                for step in key[:-1]:
                    current = current[step]
                self.assertNotEqual(current[key[-1]], value)
                current[key[-1]] = value
                with self.assertRaises(ValueError):
                    verify(self.base, p)

    def test_no_rejection_and_control(self):
        for radius, role, kind in [
            (0.00025, "guaranteed", "optimal"),
            (0.012, "discriminate_and_test", "impossible"),
        ]:
            data = demo(radius)
            p = plan(data)
            verify(data, p)
            self.assertEqual(p["role"], role)
            self.assertEqual(p["fixed"]["status"], kind)
            if radius == 0.012:
                self.assertFalse(p["nominal_compatible"])
                self.assertFalse(any(p["cuts"][p["fixed"]["obstruction"]]["forced"].values()))
        data = demo()
        for q in data["readings"]:
            z = voltage(data["reference"], q["hz"])
            q.update(real=z.real, imag=z.imag)
        p = plan(data)
        verify(data, p)
        self.assertTrue(p["nominal_compatible"])
        self.assertFalse(p.get("fixed", {}).get("tests"))

    def test_one_invalid_phase_cannot_be_deleted(self):
        d = demo()
        d["readings"][2]["real"] *= -1
        p = plan(d)
        verify(d, p)
        self.assertEqual(p["status"], "inconsistent")
        self.assertIsNone(p["action"])
        self.assertEqual([x["index"] for x in residuals(d, p)], [2])
        d["readings"][2]["real"] = 0
        self.assertEqual(plan(d)["status"], "installed_blocked")

    def test_continuous_source_guard(self):
        parent, net = ridge()
        d = demo(0.00025)
        d["source_hz"] = 2
        p = plan(d)
        verify(d, p)
        self.assertTrue(p["fixed"]["tests"])
        s, ref, *_ = context(d)
        for q in p["fixed"]["tests"]:
            h = q["hz"]
            b = s.band(h)
            radius = 2 * s.recipe(q["recipe"]).guard
            for i in range(-16, 17):
                hz = h + i / 8
                self.assertEqual(decision(b, abs(voltage(ref, hz)), radius), "pass")
                self.assertEqual(decision(b, abs(voltage(net, hz)), radius), "fail")

    def test_minimum_recalibration(self):
        before = digest(self.base)
        r = precision.optimize(self.base, 0.00025)
        self.assertEqual(digest(r), digest(read("output/trace/calibration/middle.json")))
        self.assertEqual(digest(self.base), before)
        self.assertEqual(r["best"]["indices"], [6])
        self.assertEqual(r["best"]["cost_us"], 89221)
        self.assertTrue(precision.verify(self.base, r)["exhaustive"])
        bad = deepcopy(r)
        bad["best"]["indices"] = [0]
        with self.assertRaises(ValueError):
            precision.verify(self.base, bad)
        bad = deepcopy(r)
        bad["witnesses"][0]["removable_by"].append(177)
        with self.assertRaises(ValueError):
            precision.verify(self.base, bad)
        self.assertTrue(
            precision.verify(demo(0.012), read("output/trace/calibration/wide.json"))["exhaustive"]
        )

    def test_independently_priced_example(self):
        from tools.trace_review import ridge_review

        self.assertEqual(
            ridge_review(), {"cost_us": 178428, "full_us": 1532592, "external_rerun": False}
        )

    def test_no_tightening_can_exclude_an_exact_control(self):
        data = demo()
        for q in data["readings"]:
            z = voltage(data["reference"], q["hz"])
            q.update(real=z.real, imag=z.imag)
        result = precision.optimize(data, 0.00025)
        self.assertEqual(result["status"], "impossible")
        self.assertIsNone(result["best"])
        self.assertTrue(precision.verify(data, result)["exhaustive"])
