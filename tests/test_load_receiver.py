"""Physical measurement replay contracts, with independent algebra and finite searches."""

import io
import itertools
import math
import random
import tempfile
import unittest
from contextlib import redirect_stdout
from fractions import Fraction as Q
from pathlib import Path

from nullbench.model import digest, read
from tools import load_balance as iq
from tools import load_iq, load_rf, load_trim
from tools.load_geometry import C


class Calibration(unittest.TestCase):
    def test_physical_two_way_fixture(self):
        """Start with arbitrary non-reciprocal ports and forward simulated error boxes."""
        g = random.Random(871)

        def draw(scale=1):
            return scale * complex(g.uniform(-0.68, 0.68), g.uniform(-0.68, 0.68))

        for _ in range(25):
            box = load_iq.ErrorBox(
                draw(0.05), 0.86 + draw(0.31), draw(0.42), draw(0.45), 0.82 + draw(0.3)
            )

            def meter(a, b, c, d):
                # Solve for four traveling waves by repeated propagation.
                returned = output = 0j
                for _ in range(64):
                    x = 1 + box.source * returned
                    y = box.load * output
                    returned, output = x * a + y * b, x * c + y * d
                return box.direct + box.reflect * returned, box.transmit * output

            std = [meter(k, 0, 0, k) for k in (-1, 1, 0)] + [meter(0, 1, 1, 0)]
            a, b, c, d = draw(), draw(), draw(), draw()
            f, r = meter(a, b, c, d), meter(d, c, b, a)
            for x, y in (load_iq.calibration(std).pair(f, r), load_iq.alternative(std, f, r)):
                self.assertLess(max(abs(x - c), abs(y - b)), 1e-12)

    def test_exact_image(self):
        m, c = C(Q(5, 100), Q(1001, 1000)), C(Q(-4, 1000), Q(1))
        u = Q(1, 200)
        h = float(load_trim.exact_peak(m, c, u))
        z = complex(c)
        ratios = []
        for i in range(8192):
            phase = i * math.tau / 8192
            a = complex(m) + float(u) * complex(math.cos(phase), math.sin(phase))
            ratios.append(abs((a - z) / (a + z)))
        self.assertLessEqual(max(ratios), h + 1e-14)
        self.assertLess(h - max(ratios), 3e-10)

    def test_old_and_new(self):
        a, b = load_iq.FIRST, load_iq.LAST
        pts = {a: C(0, 1), b: C(Q(1, 100), 1), iq.PROBE: C(0, Q(107, 100))}
        first = iq.classify(pts)
        self.assertTrue(
            first["accepted_before"]
            and first["all_fixed_trims_excluded"]
            and first["added_failure"]
        )
        for seed in (11, 555):
            g = random.Random(seed)
            for _ in range(200):
                t = complex(g.uniform(-0.06, 0.07), g.uniform(0.86, 1.16))
                v = [abs((complex(r) - t) / (complex(r) + t)) for r in pts.values()]
                self.assertGreater(max(v), first["unavoidable_ppm"] * 1e-6)
        pts[iq.PROBE] = C(0, 1)
        self.assertEqual(iq.classify(pts)["decision"], "pass")
        pts[iq.PROBE] = C(0, Q(102, 100))
        self.assertEqual(iq.classify(pts)["decision"], "open")
        del pts[a]
        with self.assertRaises(ValueError):
            iq.classify(pts)

    def test_csv(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            raw = "mhz,i_real,i_imag,q_real,q_imag\n1200,0,0.65,0.65,0\n1512,0,0.70,0.65,0\n1800,0,0.65,0.65,0\n"
            f = Path(tmp) / "pair.csv"
            f.write_text(raw)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(iq.main([str(f)]), 1)
                load_trim.main(["--csv", str(f), "--write", str(Path(tmp) / "result.json")])
            self.assertEqual(len(read(Path(tmp) / "result.json")["bands"]), 3)
            for bad in (
                raw + raw.splitlines()[2],
                raw.replace("1512", "1000.0"),
                raw.replace("0.65,0\n", "0,0\n"),
                raw.replace("0.70", "inf"),
            ):
                f.write_text(bad)
                with self.assertRaises(ValueError):
                    load_trim.csv_input(f)


class Scalar(unittest.TestCase):
    def test_unknown_drive_and_gain(self):
        from fractions import Fraction as F

        from tools.load_power import apart, evaluate

        points = {1200: (4, 4), 1512: (121, 100), 1800: (64, 64)}
        result = evaluate(points)
        self.assertEqual(result["decision"], "fixed-gain-excluded")
        self.assertEqual(result["minimum_scalar_readings"], 4)
        self.assertEqual(
            evaluate({h: (a * h * 7, b * h * 17) for h, (a, b) in points.items()}), result
        )
        self.assertEqual(evaluate({1200: (1, 1), 1300: (1, 1)})["decision"], "unresolved")
        self.assertFalse(apart(F(101**4), F(99**4), 10000, 0))
        self.assertTrue(apart(F(101**4 + 1), F(99**4), 10000, 0))
        eps = result["largest_excluding_error_ppm"]
        self.assertEqual(evaluate(points, eps)["decision"], "fixed-gain-excluded")
        self.assertEqual(evaluate(points, eps + 1)["decision"], "unresolved")
        for obs in ({12: (4, 2)}, {12: (0, 1), 13: (1, 1)}, {12: (2, 1), 13: (1, -1)}):
            with self.assertRaises(ValueError):
                evaluate(obs)

    def test_power_csv(self):
        from tools.load_power import OUTPUT, main

        document = read(OUTPUT)
        self.assertEqual(
            document["sources"]["repeat"]["input"]["same_pair"]["largest_excluding_error_ppm"], 6699
        )
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            p = Path(tmp) / "powers.csv"
            with redirect_stdout(io.StringIO()):
                p.write_text("mhz,i_power,q_power\n1200,0.4,0.4\n1512,0.50,0.41\n")
                self.assertEqual(main(["--csv", str(p)]), 1)
                p.write_text("mhz,i_power,q_power\n1200,0.4,0.4\n1512,0.40,0.4\n")
                self.assertEqual(main(["--csv", str(p)]), 2)


class Correction(unittest.TestCase):
    def test_quantized_codes(self):
        m = C(Q(1, 800), Q(1061, 1000))
        u = Q(1, 500)
        found = load_trim.possible(m, u)
        # Independent enumeration on a larger box using the fractional disk image.
        rows = {}
        for x in range(-12, 13):
            for y in range(245, 300):
                k = x, y
                cost = math.ceil(10**6 * load_trim.exact_peak(m, load_trim.coefficient(k), u))
                if cost <= 10000:
                    rows[k] = cost
        self.assertEqual(found, rows)
        self.assertGreater(len(found), 10)

    def test_exact_segmentation(self):
        g = random.Random(1049)
        for _ in range(12):
            pts = {
                j + 1: {v: g.randrange(1000, 8500) for v in [(0, 1), (1, 2), (1, 3)]}
                for j in range(6)
            }
            for row in pts.values():
                del row[g.choice(list(row))]
            costs = []
            for settings in itertools.product(*(row.keys() for row in pts.values())):
                counts = 1 + sum(a != b for a, b in zip(settings, settings[1:]))
                costs.append((counts, max(q[k] for q, k in zip(pts.values(), settings))))
            expected = min(costs)
            self.assertEqual(expected, (load_trim.price(pts, 10000), load_trim.optimum(pts)))
            self.assertEqual(expected[0], len(load_trim.segments(pts, 10000)))
        self.assertIsNone(load_trim.optimum({1: {(1, 2): 340}, 2: {}}))

    def test_archive_accounting(self):
        self.assertEqual(iq.plan(), read("output/loadline/iq-suite.json"))
        self.assertFalse(iq.plan()["armed"])
        a = read(load_iq.FORECAST)
        b = read(load_iq.RECEIPT)
        cal = read(load_rf.RECEIPT)
        self.assertEqual(cal["protocol"], load_rf.lock())
        self.assertEqual(b["selection"], digest(a))
        self.assertEqual(b["protocol"], load_iq.lock())
        bands = read(load_trim.RESULT)
        for label, record in (("reference", a), ("repeat", b)):
            t = record["study"]
            self.assertEqual(t["setting_mhz"], iq.PROBE)
            p = t["profiles"]["2000"]["input"]
            self.assertTrue(p["escape"])
            tab = bands["sources"][label]["input"]
            self.assertGreater(tab["gap_ppm"], 0)
            self.assertEqual(len(tab["upper_ppm"]), 601)
            for j, model in enumerate(("static", "repaired")):
                raw = [v[j] for v in tab["upper_ppm"]]
                self.assertEqual(max(raw), p[model]["worst_upper_ppm"])
                self.assertEqual(sum(x <= 10000 for x in raw), p[model]["counts"]["pass"])
            self.assertEqual(
                max(v[2] for v in tab["upper_ppm"]), tab["schedule"]["worst_upper_ppm"]
            )
        self.assertEqual(
            b["study"]["profiles"]["2000"]["input"]["repaired"]["counts"],
            {"pass": 546, "open": 47, "fail": 8},
        )
