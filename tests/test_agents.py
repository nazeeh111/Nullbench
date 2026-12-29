import io
import unittest

from nullbench.agent import Reading, Session
from nullbench.app import communicate
from nullbench.model import Tone, decode, load_case, read
from nullbench.robust import certify
from nullbench.sandbox import oracle, trial
from tools.evaluate import topology

from .test_core import DEMO, shortcase


class Agents(unittest.TestCase):
    def setUp(self):
        self.s, self.ref, self.nets = load_case(shortcase())

    def test_no_labels(self):
        session = Session(self.s, oracle(self.s, self.nets[DEMO]))
        state = session.state()
        self.assertTrue(
            set(state).isdisjoint(
                {
                    "name",
                    "title",
                    "status",
                    "net",
                    "build",
                    "case",
                    "design",
                    "reference",
                    "witness",
                }
            )
        )
        self.assertNotIn(DEMO, str(state))
        self.assertEqual(state["calls_left"], 8)
        result = session.run()
        self.assertEqual(result["outcome"], "witness")
        self.assertEqual(result["calls_left"], 7)
        self.assertLessEqual(session.spent, session.budget)

    def test_invalid_purchase_not_charged(self):
        session = Session(self.s, oracle(self.s, self.ref), budget=100)
        for t in (
            Tone(1000, "quick"),
            Tone(42001, "quick"),
            Tone(12500, "unknown"),
            Tone(19900, "fine"),
        ):
            with self.assertRaises(ValueError):
                session.step(t)
        self.assertEqual(session.spent, 0)
        self.assertEqual(session.turn, 0)

    def test_action_replay(self):
        inp = io.StringIO('{"recipe":"quick","hz":17696}\n')
        out = io.StringIO()
        communicate(Session(self.s, oracle(self.s, self.nets[DEMO])), inp, out)
        responses = list(map(decode, out.getvalue().splitlines()))
        self.assertEqual([x["outcome"] for x in responses], ["open", "witness"])
        self.assertEqual(responses[1]["calls_left"], 7)

    def test_exhaustion(self):
        s = Session(self.s, oracle(self.s, self.ref), max_calls=1)
        s.step(Tone(17500, "quick"))
        self.assertEqual(s.outcome, "exhausted")
        with self.assertRaises(ValueError):
            s.step(Tone(18000, "quick"))

    def test_bad_sample_closes_episode(self):
        s = Session(self.s, oracle(self.s, self.ref))
        s._measure = lambda t: Reading(t, 0, 0, 0)
        with self.assertRaises(ValueError):
            s.step(Tone(17500, "quick"))
        self.assertEqual(s.outcome, "instrument_error")

    def test_noise_reproducible(self):
        a = trial(self.s, self.nets[DEMO], "rational", 17, True)
        self.assertEqual(a, trial(self.s, self.nets[DEMO], "rational", 17, True))
        self.assertNotEqual(a, trial(self.s, self.nets[DEMO], "rational", 18, True))

    def test_topology_ignores_labels(self):
        r = [["R9", "in", "q", 200], ["C2", "q", "out", 1e-6], ["R1", "0", "out", 1000]]
        t = [["C4", "out", "a", 3e-6], ["R1", "a", "in", 50], ["R5", "out", "0", 100]]
        self.assertEqual(topology(r), topology(t))
        self.assertNotEqual(topology(r), topology(self.ref))

    def test_robustness(self):
        outcome = certify(shortcase(), read("examples/ridge-tolerances.json"))
        self.assertEqual(outcome["universal"]["hz"], 18206)
        self.assertGreater(outcome["corner_at_nominal"], 0.93)
        self.assertLess(outcome["universal"]["max_with_error_and_guard"], 0.93)
        self.assertEqual(outcome["premium_us"], 114)

    def test_wrong_topology(self):
        d = shortcase()
        d["builds"][DEMO].append(["R44", "out", "0", 10000])
        with self.assertRaises(ValueError):
            certify(d, read("examples/ridge-tolerances.json"))
