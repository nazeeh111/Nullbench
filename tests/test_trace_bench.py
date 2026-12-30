"""Inert commissioning checks. No test constructs a network transport."""

from __future__ import annotations

import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from nullbench.emulator import Emulated, demonstration_profile
from nullbench.model import canonical
from tests.test_core import tmp
from tools import trace_bench as bench
from tools.trace_cases import demo, issue, ridge
from tools.trace_io import json_bytes


def small():
    parent, net = ridge()
    parent["spec"]["legacy"] = parent["spec"]["legacy"][:1]
    parent["spec"]["recipes"][0]["records"] = 1
    return issue(parent, net, 0.012, 93), net


class Controller(unittest.TestCase):
    def setUp(self):
        self.data, self.net = small()
        self.program = bench.compile_program(self.data, 2)
        self.profile = demonstration_profile(self.program["search"])

    def test_preparation_strips_inputs(self):
        base = bench.compile_program(demo())
        self.assertEqual(base, bench.decode(canonical(base)))
        fresh = demo()
        fresh["readings"][0].update(real=0, imag=0.4)
        self.assertEqual(bench.compile_program(fresh), base)
        self.assertNotIn("readings", base["input"])
        self.assertNotIn("builds", canonical(base))
        for name, value in (("max_calls", 8), ("prior_id", "changed")):
            bad = deepcopy(base)
            bad["search"][name] = value
            with self.assertRaises(ValueError):
                bench.program_check(bad)
        with self.assertRaises(ValueError):
            bench.compile_program(fresh, cap=9)
        with self.assertRaises(ValueError):
            bench.compile_program(fresh, budget_us=3000001)

    def test_program_requires_no_readings_or_hidden_design(self):
        from tools.trace_io import template

        a = bench.compile_program(demo())
        with tmp() as wd:
            path = Path(wd)
            (path / "reference.cir").write_text(template()["reference.cir"])
            (path / "spec.json").write_bytes(json_bytes(demo()["spec"]))
            prepared = bench.compile_program(bench.design_input(path))
            self.assertEqual(prepared["search"]["fixed"], a["search"]["fixed"][:4])
            self.assertNotIn("readings", prepared["input"])
            parent, unit = ridge()
            case = dict(**parent, format="nullbench/1", builds={"impossible": unit})
            (path / "case.json").write_bytes(json_bytes(case))
            p = bench.compile_program(bench.design_input(path / "case.json"))
            self.assertNotIn("aux1", canonical(p))
            self.assertNotIn("builds", canonical(p))

    def test_no_transport_until_verified(self):
        with (
            tmp() as temp,
            patch.object(
                bench.rp, "TCP", side_effect=AssertionError("transport opened")
            ) as factory,
        ):
            dest = Path(temp) / "missing"
            with self.assertRaises(ValueError):
                bench.capture(self.program, self.profile, dest, arm="none")
            self.assertFalse(dest.exists())
            local = {
                **self.profile,
                "host": "192.168.1.7",
                "idn": "TEST-DEVICE",
                "asset": "fixture",
                "dut": "x",
                "operator": "fixture",
                "lab": "test",
                "calibration": "test",
                "fixture": "test",
            }
            # A code for the unmodified search is insufficient for the adaptive program.
            approval = bench.authorization(self.program, local)
            other = bench.compile_program(self.data, cap=1)
            self.assertNotEqual(
                bench.authorization(other, {**local, "plan": other["search"]["id"]}), approval
            )
            with self.assertRaisesRegex(ValueError, "approval"):
                bench.capture(self.program, local, dest, arm="wrong")
            with self.assertRaises(ValueError):
                bench.capture(self.program, {**local, "role": "control"}, dest, arm=approval)
            factory.assert_not_called()
            self.assertFalse(dest.exists())

    def test_read_only_identity_gate_and_shutdown(self):
        for fault in (
            "wrong_device",
            "busy",
            "hot",
            "wrong_voltage",
            "interrupt",
            "timeout",
            "clip",
        ):
            with self.subTest(fault=fault):
                f = Emulated(self.net, self.profile, fault=fault)
                failure = {"timeout": TimeoutError, "interrupt": KeyboardInterrupt}.get(
                    fault, ValueError
                )
                with self.assertRaises(failure):
                    bench.protocol(self.program, self.profile, f)
                if fault in ("wrong_device", "busy"):
                    self.assertTrue(all(x.endswith("?") for x in f.events))
                if fault in ("hot", "wrong_device", "wrong_voltage", "busy"):
                    self.assertEqual(f.bursts, 0)
                else:
                    self.assertEqual(f.bursts, 1)
                    self.assertEqual(f.state["OUTPUT1:STATE"], "OFF")
                    self.assertFalse(f.started)

    def test_interrupted_run_is_never_retried(self):
        with tmp() as temp:
            f = Emulated(self.net, self.profile, fault="interrupt")
            p = Path(temp) / "interrupted"
            with self.assertRaises(KeyboardInterrupt):
                bench.capture(self.program, self.profile, p, fixture=f)
            self.assertTrue(f.closed)
            self.assertTrue((p / "intent.json").is_file())
            self.assertFalse((p / "result.json").exists())
            unused = Emulated(self.net, self.profile)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                bench.capture(self.program, self.profile, p, fixture=unused)
            self.assertEqual(unused.events, [])

    def test_completed_readback_and_modified_decision(self):
        program = bench.compile_program(self.data, cap=1, budget_us=1)
        profile = demonstration_profile(program["search"])
        with tmp() as temp:
            path = Path(temp) / "capture"
            transport = Emulated(self.net, profile)
            result = bench.capture(program, profile, path, fixture=transport)
            self.assertEqual(result["derived"]["outcome"], "budget")
            self.assertEqual(result["derived"]["calls"], 0)
            self.assertEqual(transport.bursts, 1)
            fresh = Emulated(self.net, profile)
            self.assertEqual(bench.capture(program, profile, path, fixture=fresh), result)
            self.assertFalse(fresh.events)
            altered = deepcopy(result)
            altered["derived"]["outcome"] = "witness"
            (path / "result.json").write_bytes(json_bytes(altered))
            with self.assertRaisesRegex(ValueError, "decisions differ"):
                bench.inspect(path)

    def test_dut_must_pass_installed_suite_before_probing(self):
        bad = [["R1", "in", "out", 1000], ["R2", "out", "0", 1000]]
        f = Emulated(bad, self.profile)
        result, _ = bench.protocol(self.program, self.profile, f)
        self.assertEqual(result["outcome"], "installed_blocked")
        self.assertEqual(result["calls"], 0)
        self.assertEqual(result["decisions"], [])
        self.assertEqual(f.bursts, 1)
