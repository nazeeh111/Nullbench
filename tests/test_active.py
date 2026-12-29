import io
import json
import unittest
from fractions import Fraction as F

from nullbench.forest import Response, atlas
from nullbench.model import Spec, read
from tools.active import ROOT, contest, inspect
from tools.active_freeze import locked
from tools.active_spice import values
from tools.opamps import cases, response, stability, voltage


class HeldOutActive(unittest.TestCase):
    def test_reference_and_unequal_degrees(self):
        self.assertEqual(len(locked()["references"]), 5)
        n = 0
        for case in cases():
            spec = Spec.parse(case["spec"])
            r, _ = response(spec.name, case["reference"])
            exact = atlas(spec, r)
            self.assertTrue(
                all(label == "pass" for spans in exact["ranges"].values() for a, b, label in spans)
            )
            for band in spec.bands:
                for h in (band.lo, band.hi, (band.lo + band.hi) // 2):
                    self.assertAlmostEqual(abs(voltage(r, h)), r.gain(h), places=9)
            self.assertEqual(len(case["builds"]), 59)
            n += 1
        self.assertEqual(n, 5)
        r = Response(0, (1,), (1, 2), (1,), (1, 4))
        self.assertEqual(r.above(F(1)), (0, -4))
        self.assertEqual(Response(0, (1, 2), (1,), (1, 4), (1,)).above(F(1)), (0, 4))

    def test_unstable_stage_and_missing_row(self):
        with self.assertRaises(ValueError):
            stability([F(1), F(-2), F(1)])
        with self.assertRaises(ValueError):
            stability([F(1), F(0), F(1)])
        s = Spec.parse(next(cases())["spec"])
        with self.assertRaisesRegex(ValueError, "missing"):
            list(values(b"1000 1 0\n", s))
        with self.assertRaisesRegex(ValueError, "misaligned"):
            list(values(b"1000 nan 5\n", s))

    def test_retained_regressions_and_controls(self):
        for case in cases():
            name = case["spec"]["name"]
            r = read(ROOT / name / "proof.json")
            target = next((k for k, entry in r["builds"].items() if "witness" in entry), None)
            self.assertEqual(inspect(ROOT, name, "reference")["verdict"], "pass")
            if target:
                self.assertEqual(inspect(ROOT, name, target, True)["verdict"], "pass")
                self.assertEqual(inspect(ROOT, name, target, False)["verdict"], "fail")
        with self.assertRaises(ValueError):
            inspect(ROOT, "../invalid", "reference")

    def test_anonymous_host(self):
        source = io.StringIO('{"stop":true}\n' * 6)
        sink = io.StringIO()
        report = contest(ROOT, 6, 17, True, source, sink)
        self.assertEqual(report["score"]["episodes"], 6)
        self.assertEqual(report["score"]["verified"], 0)
        for state in (json.loads(s) for s in sink.getvalue().splitlines()[:-1]):
            self.assertFalse(
                {"family", "name", "model", "build", "reference", "truth"} & set(state)
            )
            self.assertEqual(state["calls_left"], 8)
