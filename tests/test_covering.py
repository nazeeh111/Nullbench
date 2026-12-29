import random
import unittest
from copy import deepcopy

from nullbench.forest import Response
from nullbench.model import Spec, Tone, voltage
from tools.active_prices import cheaper_path
from tools.covering import optimize, verify
from tools.development import contract
from tools.population import inputs, keyset
from tools.portproof import identical, network_port, technique


def oracle(s, rows):
    queries = [Tone(h, r.name) for b in s.bands for h in range(b.lo, b.hi + 1) for r in s.recipes]
    d = {0: 0}
    for t in queries:
        cover = sum(
            1 << i
            for i, x in enumerate(rows.values())
            if any(v == "fail" and a <= t.hz <= b for a, b, v in x[t.recipe])
        )
        for mask, c in list(d.items()):
            d[mask | cover] = min(d.get(mask | cover, 10**12), c + s.cost(t))
    return d[(1 << len(rows)) - 1]


class SharedPrice(unittest.TestCase):
    def test_empty_and_random_nonconvex(self):
        rng = random.Random(315)
        raw = contract("example", "Example", [("band", 2100, 2108, 0.1, 0.4)], [2100])
        s = Spec.parse(raw)
        for count in [0, 1, 2, 6, 10] * 6:
            rows = {}
            for j in range(count):
                case = {}
                guarantee = rng.randrange(2101, 2109)
                for r in s.recipes:
                    case[r.name] = [
                        [
                            h,
                            h,
                            "fail"
                            if h == guarantee or h > 2100 and rng.uniform(0, 1) < 0.26
                            else "pass",
                        ]
                        for h in range(2100, 2109)
                    ]
                rows[f"n{j}"] = case
            proof = optimize(s, rows, list(rows))
            expected = oracle(s, rows)
            self.assertEqual(proof["minimum_us"], expected)
            self.assertEqual(verify(raw, rows, rows, proof), expected)
            if count:
                bad = deepcopy(proof)
                bad["bounds"][-1][-1] += 1
                with self.assertRaises(ValueError):
                    verify(raw, rows, rows, bad)
                bad = deepcopy(proof)
                bad["commands"][0]["mask"] = "0"
                with self.assertRaises(ValueError):
                    verify(raw, rows, rows, bad)
                bad = deepcopy(proof)
                bad["tests"].clear()
                with self.assertRaises(ValueError):
                    verify(raw, rows, rows, bad)

    def test_many_redundant_obligations(self):
        raw = contract("set", "Set", [("b", 1000, 2000, 0.1, 0.4)], [1000])
        s = Spec.parse(raw)
        data = {
            str(i): {
                recipe.name: [
                    [1000, 1199, "pass"],
                    [1200, 1399 + i, "fail"],
                    [1400 + i, 2000, "pass"],
                ]
                for recipe in s.recipes
            }
            for i in range(415)
        }
        result = optimize(s, data, data)
        self.assertEqual(len(result["basis"]), 1)
        self.assertEqual(len(result["tests"]), 1)
        self.assertEqual(verify(raw, data, data, result), s.cost(Tone(1399, "quick")))

    def test_lower_price_exclusion_detects_cheaper(self):
        self.assertGreater(cheaper_path([1, 2, 3], [1, 1, 5], 3, 2)["lower_price_states"], 0)
        with self.assertRaisesRegex(ValueError, "cheaper"):
            cheaper_path([1, 2, 3], [1, 1, 5], 3, 3)


class ImpedanceIdentity(unittest.TestCase):
    def test_unseen_orders_and_both_ends(self):
        for f in inputs():
            ref = f["reference"]
            p = network_port(ref)
            nets = list(keyset(f).values())
            self.assertEqual(len(nets), 1904)
            for i in (17, 1617):
                net = nets[i]
                w = technique(p, net[-3:])
                self.assertTrue(identical(w, Response.from_net(net)))
                for h in (500, 14413, 99781):
                    self.assertAlmostEqual(w.gain(h), abs(voltage(net, h)), places=9)
