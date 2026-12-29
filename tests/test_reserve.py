import unittest
from fractions import Fraction as F
from pathlib import Path

from nullbench.app import main
from nullbench.forest import Response
from nullbench.model import Tone, load_case, read, save
from nullbench.plan import verify_plan
from nullbench.reserve import certify, reserve, window
from nullbench.search import replay

from .test_core import DEMO, shortcase, tmp


class RobustWindows(unittest.TestCase):
    def test_hidden_fractional_failure(self):
        # (f² - 81/16)² - 1/1000 is positive at 2, 2.5 and 3 Hz, negative at 2.25.
        center = F(81, 16)
        p = (center**2 - F(1, 1000), -2 * center, 1)
        n, bad = certify([(p, True)], 2, 3)
        self.assertEqual(n, 0)
        self.assertEqual(F(bad), F(9, 4))
        better = (center**2 + F(1, 1000), -2 * center, 1)
        leaves, bad = certify([(better, True)], 2, 3)
        self.assertIsNone(bad)
        self.assertGreater(leaves, 1)

    def test_touching(self):
        self.assertEqual(certify([((-4, 1), False)], 2, 4), (1, None))
        self.assertIsNotNone(certify([((-4, 1), True)], 2, 4)[1])

    def test_reference_and_no_room_for_source_error(self):
        d = shortcase()
        d["spec"]["legacy"] = d["spec"]["legacy"][:1]
        b = d["spec"]["bands"][0]
        d["spec"]["bands"] = [{**b, "hi": 1000}, {**b, "label": "tight", "lo": 17696, "hi": 17696}]
        record = reserve(d)
        self.assertEqual(record["builds"][DEMO]["status"], "no_robust_setting")
        self.assertEqual(record["suite"]["added"], [])
        self.assertEqual(record["suite_us"], 0)

    def test_guaranteed_probe_at_fixed_components(self):
        d = shortcase()
        record = reserve(d)
        self.assertEqual(record["suite"]["legacy"], d["spec"]["legacy"])
        row = record["builds"][DEMO]
        self.assertEqual(row["status"], "guaranteed")
        self.assertFalse(row["nominal_witness_robust"])
        self.assertEqual(row["witness"]["hz"], 18593)
        self.assertEqual(row["witness"]["premium_us"], 22)
        s, ref, nets = load_case(d)
        t = Tone(18593, "quick")
        self.assertTrue(window(s, t, Response.from_net(nets[DEMO]), "fail")["certified"])
        self.assertFalse(
            window(s, Tone(18594, "quick"), Response.from_net(nets[DEMO]), "fail")["certified"]
        )
        self.assertEqual(replay(d, record["suite"], ref)["verdict"], "pass")
        self.assertEqual(replay(d, record["suite"], nets[DEMO])["verdict"], "fail")

    def test_legacy_not_guaranteed(self):
        d = shortcase()
        d["spec"]["bands"][0]["maximum"] = 1.015
        r = reserve(d)
        self.assertTrue(r["reference_original_not_guaranteed"])
        self.assertTrue(r["builds"][DEMO]["original_not_guaranteed"])
        self.assertNotEqual(r["builds"][DEMO]["status"], "guaranteed")

    def test_extension_is_monotone(self):
        d = shortcase()
        from nullbench.search import analyze

        baseline = analyze(d)
        older = baseline["suite"]
        patch = reserve(d, baseline, prior=older)
        self.assertEqual(patch["preserved"], 1)
        self.assertEqual(patch["suite"]["added"][:1], older["added"])
        self.assertEqual(patch["suite"]["added"][-1]["hz"], 18593)
        repeat = reserve(d, baseline, prior=patch["suite"])
        self.assertIn(DEMO, repeat["already_covered"])
        self.assertEqual(repeat["suite"], patch["suite"])
        self.assertEqual(repeat["suite_us"], 0)
        with self.assertRaisesRegex(ValueError, "different contract"):
            reserve(d, baseline, prior={**older, "binding": "wrong"})

    def test_cli(self):
        with tmp() as folder:
            p = Path(folder)
            save(p / "in.json", shortcase())
            dest = p / "estimates"
            self.assertEqual(main(["reserve", str(p / "in.json"), "--out", str(dest)]), 0)
            _, tones = verify_plan(read(dest / "witnesses" / (DEMO + ".plan.json")))
            self.assertEqual(tones[-1], Tone(18593, "quick"))
            verify_plan(read(dest / "regression.plan.json"))
