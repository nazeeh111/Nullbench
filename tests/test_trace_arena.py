"""Agent replay is externally charged. Fragile observations stay out of field evidence."""

from __future__ import annotations

import io
import unittest
from copy import deepcopy
from pathlib import Path

from nullbench.model import decode, read, voltage
from nullbench.search import replay
from tests.test_core import tmp
from tools import arena, repeatability, stable_suite
from tools.trace_cases import demo, ridge
from tools.trace_delivery import export, solve
from tools.trace_review import cases


class Protocol(unittest.TestCase):
    def sample(self):
        parent, net = ridge()
        return arena.Transfer(parent, dict(kind="link", net=net), 0.0003, 77)

    def test_line_agent_observes_no_unit_or_truth(self):
        task = self.sample()
        source = io.StringIO('{"hz":15923,"recipe":"quick"}\n')
        output = io.StringIO()
        row = arena.play(task, arena.request(source, output))
        self.assertEqual(row["outcome"], "witness")
        self.assertEqual(row["purchases"], 1)
        self.assertEqual(row["spent_us"], 89221)
        message = decode(output.getvalue())
        self.assertEqual(
            set(message), {"format", "task", "trace", "purchases", "remaining", "spent_us"}
        )
        self.assertEqual(message["remaining"], 4)
        self.assertEqual(message["trace"]["reference"], ridge()[0]["reference"])
        self.assertNotIn("builds", message["trace"])
        self.assertNotIn("net", message["trace"])
        self.assertNotIn("aux0", output.getvalue())
        self.assertEqual(arena.replay(self.sample(), row), row)
        for key, value in [
            ("spent_us", 0),
            ("outcome", "abstained"),
            ("positive", False),
            ("initial", "0" * 64),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                arena.replay(self.sample(), {**row, key: value})

    def test_abstention_and_order(self):
        row = arena.play(self.sample(), lambda message: {"stop": True})
        self.assertEqual((row["spent_us"], row["purchases"], row["outcome"]), (0, 0, "abstained"))
        with self.assertRaises(ValueError):
            arena.replay(self.sample(), {**row, "events": row["events"] * 2})
        with self.assertRaises(ValueError):
            arena.play(self.sample(), lambda _: dict(hz=1000, recipe="quick"))
        with self.assertRaises(ValueError):
            arena.play(self.sample(), lambda _: dict(hz=900, recipe="quick"))
        with self.assertRaises(ValueError):
            arena.play(self.sample(), lambda _: dict(stop=1))
        for value in ['{"stop":true,"stop":true}\n', "[]\n", '{"stop":true}', " " * 1025 + "\n"]:
            with self.assertRaises(ValueError):
                arena.request(io.StringIO(value), io.StringIO())({})

    def test_agent_cannot_change_observations(self):
        def agent(message):
            message["trace"]["readings"].clear()
            message["trace"]["spec"]["bands"][0]["maximum"] = 0
            return {"stop": True}

        result = arena.play(self.sample(), agent)
        self.assertEqual(result["initial"], result["final"])

    def test_unconfirmed_ends_trial_and_still_costs(self):
        original = read("output/trace/arena/new-inverse.json")
        missed = [r for r in original["records"] if r["outcome"] == "unconfirmed"]
        self.assertEqual(len(missed), 1)
        row = missed[0]
        self.assertGreater(row["spent_us"], 0)
        self.assertEqual(row["borderline"]["model_grade"], "uncertain")
        self.assertEqual(arena.scores([row])["caught"], 0)
        self.assertEqual(arena.scores([row])["unconfirmed"], 1)


class Repeat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = {k: (data, unit, solve(data)) for k, data, unit in cases()}

    def test_marginal_rejection_repaired(self):
        data, unit, files = self.samples["single"]
        r = files["repeat.json"]
        self.assertEqual(r["single"]["status"], "optimal")
        self.assertIsNotNone(r["single"]["obstruction"])
        self.assertEqual(r["single"]["observed"]["hz"], 13595)
        self.assertEqual(r["single"]["best"]["hz"], 13779)
        self.assertLess(abs(voltage(unit, 13595)), 0.704)
        self.assertGreater(abs(voltage(unit, 13779)), 0.708)
        self.assertEqual(files["repeat-part1.plan.json"]["fixed"][-1]["hz"], 13779)
        self.assertEqual(files["trace-part1.plan.json"]["fixed"][-1]["hz"], 13595)
        self.assertFalse(files["dispatch.json"]["field_confirmed"])
        stable_suite.check(data, r)
        changed = deepcopy(r)
        changed["single"]["obstruction"] = None
        with self.assertRaises(ValueError):
            stable_suite.check(data, changed)

    def test_minimum_cover_can_require_multiple_frequencies(self):
        data, unit, files = self.samples["sequence"]
        r = files["repeat.json"]
        self.assertEqual(r["single"]["status"], "impossible")
        self.assertEqual([t["hz"] for t in r["tests"]], [3128, 3126, 3112])
        self.assertEqual(r["portfolio"]["fixed"]["lower_us"], 367209)
        self.assertEqual(
            replay(files["case.json"], files["repeat.suite.json"], unit)["verdict"], "fail"
        )
        self.assertEqual(
            replay(files["case.json"], files["repeat.suite.json"], data["reference"])["verdict"],
            "pass",
        )
        stable_suite.check(data, r)
        with tmp() as wd:
            export(Path(wd), files)
        for key in ("tests", "cuts"):
            fake = deepcopy(r)
            if key == "tests":
                fake["tests"] = fake["tests"][:-1]
            else:
                fake["portfolio"]["cuts"][0]["values"][0] = "0"
            with self.assertRaises(ValueError):
                stable_suite.check(data, fake)

    def test_direct_replay_guarantee_on_unmodeled_unit(self):
        d = demo()
        d["readings"][3]["real"] *= -1
        d["readings"].append(dict(hz=16020, recipe="quick", real=0.4, imag=0, radius=0.005))
        r = repeatability.certificate(d)
        repeatability.verify(d, r)
        self.assertEqual(r["status"], "outside_model")
        self.assertEqual(r["direct"]["hz"], 16020)
        d["source_hz"] = 1
        changed = repeatability.certificate(d)
        self.assertIsNone(changed["direct"])
        self.assertIsNone(repeatability.preferred(changed))

    def test_one_new_failure_is_required(self):
        with self.assertRaises(ValueError):
            repeatability.certificate(demo())
