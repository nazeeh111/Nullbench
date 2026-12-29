"""Test the public score replay and hardware protocol without any capture file."""

import csv
import unittest
from pathlib import Path

from nullbench.adc import acquire_pair
from nullbench.model import read
from tests.test_core import tmp
from tools.paired import HEADER, read_table, replay, summarize


class ScoreTable(unittest.TestCase):
    def test_only_ideal_miss(self):
        d = replay("ridge", "d18def09bc08a")
        self.assertEqual(d["truth"], "counterexample")
        self.assertEqual(d["fail_hz"]["quick"], [[15836, 15996]])
        self.assertEqual(d["minimum"]["hz"], 15994)
        self.assertEqual(d["minimum"]["cost_us"], 89198)
        self.assertEqual(len(d["episodes"]), 4)
        first = d["episodes"][0]
        self.assertEqual((first["agent"], first["mode"]), ("rational", "ideal"))
        self.assertEqual(first["grade"], "exhausted")
        self.assertEqual(len(first["path"]), 8)
        self.assertTrue(all(x["hz"] < 15836 for x in first["path"]))

    def test_rejects_invalid_decision_cost_and_count(self):
        with tmp() as root:
            f = Path(root) / "grades.csv"
            valid = ["sample"] + ["exhausted", "8", "1150000"] * 4

            def write(*rows):
                with f.open("w", newline="") as stream:
                    csv.writer(stream).writerows([HEADER, *rows])

            write(valid)
            scores = read_table(f, {"sample"})["sample"]
            self.assertEqual(scores["ideal", "rational"][1:], (8, 1150000))
            for charge in (
                ["exhausted", "9", "1150000"],
                ["verified", "0", "0"],
                ["unknown", "1", "88"],
                ["legacy_blocked", "1", "88"],
                ["verified", "1", "3000001"],
            ):
                write([valid[0], *charge, *valid[4:]])
                with self.assertRaises(ValueError):
                    read_table(f, {"sample"})
            write(valid, valid)
            with self.assertRaises(ValueError):
                read_table(f, {"sample"})
            write()
            with self.assertRaises(ValueError):
                read_table(f, {"sample"})
            scores["ideal", "rational"] = ("verified", 1, 88123)
            with self.assertRaises(ValueError):
                summarize([("sample", "conforming_on_grid", scores)])


class SyntheticJig(unittest.TestCase):
    """Exercise serial sequencing and deactivation with generated ADC values."""

    def setUp(self):
        self.policy = read("results/adc.json")["policy"]
        self.sn = "virtual1"
        self.commands = []
        self.duty = None

    def exchange(self, command):
        self.commands.append(command)
        if command == "n":
            return self.sn
        if command.startswith("p "):
            self.duty = int(command.split()[1])
            return f"Set PWM duty:{self.duty:5d}"
        self.assertEqual(command, "a 12")
        value = 511 if self.duty in (4098, 4146) else self.duty // 8
        return ",".join([str(value)] * 12)

    def test_plateau_pass_then_fail(self):
        delays = []
        result = acquire_pair(self.exchange, delays.append, self.policy, self.sn)
        self.assertEqual([t["decision"] for t in result["legacy"]], ["pass"] * 5)
        self.assertEqual(result["added"]["decision"], "fail")
        self.assertEqual(result["added"]["duty"], [4098, 4146])
        self.assertEqual(self.commands[-1], "p 0")
        self.assertEqual(delays, [1] + [0.045] * 12)

    def test_bad_identity_and_rejected_reading(self):
        with self.assertRaisesRegex(ValueError, "identity"):
            acquire_pair(self.exchange, lambda _: None, self.policy, "virtual2")
        self.assertEqual(self.commands, ["n"])

        def faulty(command):
            return "0,1,2" if command == "a 12" else self.exchange(command)

        with self.assertRaisesRegex(ValueError, "twelve"):
            acquire_pair(faulty, lambda _: None, self.policy, self.sn)
        self.assertEqual(self.commands[-1], "p 0")

    def test_no_purchase_if_original_fails(self):
        def flat(command):
            return ",".join(["511"] * 12) if command == "a 12" else self.exchange(command)

        result = acquire_pair(flat, lambda _: None, self.policy, self.sn)
        self.assertIsNone(result["added"])
        self.assertNotIn("p 4098", self.commands)
        self.assertEqual(self.commands[-1], "p 0")
