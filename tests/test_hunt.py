import math
import unittest
from pathlib import Path
from unittest.mock import patch

from nullbench.journal import inspect
from nullbench.model import digest, read, save, voltage
from tools.hunt import requirements, run
from tools.hypotheses import branches, driving_impedance, parts, propose

from .test_core import tmp

A = Path("examples/spice")
S = A / "rc-stop.json"
R = A / "rc-control.cir"


class ReferenceDiscovery(unittest.TestCase):
    def test_port_identity_on_both_attachments(self):
        _, ref, _, _ = requirements(S, R)
        self.assertEqual(len(list(branches())), 1904)
        for f in (100, 1753, 16540, 29999):
            h = voltage(ref, f)
            z = driving_impedance(ref, f)
            for target in ("in", "0"):
                extra = parts(ref, 47, 0.0047, 22e-9, target)
                zz = 47 + 1j * (math.tau * f * 0.0047 - 1 / (math.tau * f * 22e-9))
                expected = h + ((1 if target == "in" else 0) - h) * z / (zz + z)
                self.assertLess(abs(voltage(ref + extra, f) - expected), 1e-10)
        self.assertEqual(digest(ref), digest(requirements(S, R)[1]))

    def test_both_branches_and_published_history(self):
        for key, spec, net, path in [
            ("ridge", A / "spec.json", A / "nominal.cir", "shunt"),
            ("rc", S, R, "bridge"),
        ]:
            s, ref, d, base = requirements(spec, net)
            forecast = propose(s, ref, base)
            self.assertEqual(forecast["proposal"]["attachment"], path)
            self.assertEqual(sum(forecast["counts"].values()), 1904)
            dest = Path("output/hunt") / key
            if (dest / "setup.json").is_file():
                proof = run(spec, net, dest, 3, audit=True)
            else:
                # Source edition. Rebuild offline and compare the same settings.
                fixture = tmp()
                self.addCleanup(fixture.cleanup)
                expected = read(dest / "reports/003.json")
                dest = Path(fixture.name) / "demo"
                proof = run(spec, net, dest, 3)
                for label in ("added", "id", "gain", "cost_us"):
                    self.assertEqual(
                        [q[label] for q in expected["decisions"]],
                        [q[label] for q in proof["decisions"]],
                    )
            self.assertEqual(proof["completed"], 3)
            self.assertEqual(
                [v["prior_tests"] for v in proof["decisions"]],
                [len(s.legacy) + n for n in range(3)],
            )
            self.assertEqual(inspect(dest / "history")["id"], proof["history_head"])

    def test_zero_means_no_proposal(self):
        with tmp() as site:
            source = read(S)
            source["bands"][0]["lo"] = 30000
            source["legacy"] = source["legacy"][1:]
            spec = Path(site) / "one.json"
            save(spec, source)
            work = Path(site) / "trial"
            result = run(spec, R, work)
            self.assertEqual(result["completed"], 0)
            self.assertEqual(result["stopped"]["counts"], {"outside_search": 1904})
            self.assertIsNone(result["history_head"])
            self.assertFalse((work / "history").exists())
            self.assertEqual(run(spec, R, work, audit=True), result)

    def test_control_failure_before_new_workspace(self):
        with tmp() as site:
            source = read(S)
            source["bands"][0]["maximum"] = 0.23
            spec = Path(site) / "invalid.json"
            work = Path(site) / "hunt"
            save(spec, source)
            with self.assertRaisesRegex(ValueError, "reference failed"):
                run(spec, R, work)
            self.assertFalse(work.exists())

    def test_recover_interruption_and_reject_modified_prior(self):
        with tmp() as site:
            work = Path(site) / "hunt"
            with patch("tools.hunt.strengthen", side_effect=RuntimeError("interrupted")):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    run(S, R, work, 1)
            stored = work / "rounds/001.json"
            before = stored.read_bytes()
            self.assertFalse((work / "history").exists())
            first = run(S, R, work, 1)
            self.assertEqual(stored.read_bytes(), before)
            self.assertEqual(run(S, R, work, 1), first)
            self.assertEqual(inspect(work / "history")["generation"], 1)
            f = work / "runs" / first["run"] / "Lab.html"
            f.write_text("do not modify")
            with self.assertRaisesRegex(ValueError, "altered campaign"):
                run(S, R, work, 2)
            self.assertEqual(f.read_text(), "do not modify")
            self.assertEqual(inspect(work / "history")["generation"], 1)
            self.assertFalse((work / "rounds/002.json").exists())

    def test_hunt_does_not_run_arbitrary_input(self):
        with tmp() as folder:
            deck = Path(folder) / "custom.cir"
            deck.write_text("R1 in out 100\nC1 out 0 10n\n.control\n.endc\n.end\n")
            with self.assertRaisesRegex(ValueError, "unsupported"):
                run(S, deck, Path(folder) / "result")
