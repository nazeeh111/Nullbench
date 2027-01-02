"""Rejection certificates should work with truly absent current readings."""

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from nullbench.model import read
from tools import field_charge as reader
from tools import field_example, fieldcheck
from tools.field_source import ROOT

TRACE = b"""Time,Voltage_measured,Current_measured
0,4.2,0
10,3.9,-2
20,3.8,-2
40,3.7,-2
80,3.6,-2
120,3.1,-2
160,2.6,-2
"""


class ChargeAdapter(unittest.TestCase):
    def test_purchased_only(self):
        for limit in range(92, 95):
            r = reader.evaluate(TRACE, limit=limit, amperes=2)
            if r["minimum"] and r["minimum"] < 3:
                break
        self.assertGreater(r["minimum"], 0)
        short = field_example.redact(TRACE, r["indices"])
        self.assertIn(b",\n", short)
        replay = reader.evaluate(short, frozen=r)
        self.assertEqual(replay["upper_uah"], r["upper_uah"])
        self.assertEqual(replay["paid"], r["minimum"])
        self.assertEqual(replay["prior"], reader.digest(r))
        with self.assertRaises(ValueError):
            reader.evaluate(short, limit=limit, amperes=2)
        with self.assertRaises(ValueError):
            reader.evaluate(short, limit=limit, frozen=r)

    def test_explicit_hold(self):
        r = reader.evaluate(TRACE.replace(b"2.6,", b"2.697,"), limit=100, amperes=2)
        self.assertEqual(r["status"], "hold")
        with self.assertRaises(ValueError):
            reader.evaluate(TRACE, frozen=r)
        r = reader.evaluate(TRACE, limit=1, amperes=2)
        self.assertEqual(r["status"], "hold")
        self.assertFalse(r["minimum_proved"])

    def test_invalid_inputs(self):
        for a, b in (
            (b"Voltage_measured", b"Time"),
            (b"40,", b"20,"),
            (b"40,", b"79,"),
            (b"3.8,-2", b"2.8,-2"),
            (b"3.1,-2", b"3.1,+2"),
            (b"3.9,-2", b"3.9,-2.2"),
        ):
            with self.assertRaises(ValueError):
                reader.evaluate(TRACE.replace(a, b), limit=99, amperes=2)

    def test_reused_plan_cannot_change_guard(self):
        initial = reader.evaluate(TRACE, limit=99, amperes=2)
        self.assertEqual(initial["minimum"], 0)
        initial["settings"]["voltage_uv"] = 0
        with self.assertRaises(ValueError):
            reader.evaluate(TRACE, frozen=initial)

    def test_real_mask(self):
        p = read(ROOT / "cell/example.json")
        s, indices = reader.policy(p["plan"])
        self.assertEqual((s.limit_mah, s.nominal_a, len(indices)), (1400, 2, 27))
        self.assertEqual(
            [v["optimistic_uah"] for v in p["observations"]], [1399973, 1394138, 1388602]
        )

    def test_cli(self):
        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            f = Path(d).resolve() / "capture.csv"
            f.write_bytes(TRACE)
            plan = f.with_suffix(".json")
            args = ["charge", str(f), "--limit-mah", "99", "--nominal-a", "2", "--out", str(plan)]
            self.assertEqual(fieldcheck.main(args), 0)
            self.assertEqual(fieldcheck.main([*args, "--check"]), 0)
            self.assertEqual(fieldcheck.main(["charge", str(f), "--reuse", str(plan)]), 0)
            self.assertEqual(
                fieldcheck.main(["charge", str(f), "--reuse", str(plan), "--nominal-a", "1"]), 2
            )
            self.assertEqual(fieldcheck.main(["charge", str(f)]), 2)
