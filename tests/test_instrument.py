from __future__ import annotations

import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, patch

from nullbench.emulator import Emulated, demonstration_profile
from nullbench.field import fixed_from_capture, verified_extension
from nullbench.journal import initial
from nullbench.model import Tone, digest, load_case, save, voltage
from nullbench.plan import acquisition, compile_plan, configuration, verify_plan
from nullbench.rp import (
    TCP,
    Recorder,
    acquire,
    arm_code,
    capture,
    confirm,
    inspect_capture,
    run_protocol,
    same_reduction,
    samples,
    validate,
)

from .test_core import DEMO, shortcase, tmp


class Bench(unittest.TestCase):
    def setUp(self):
        self.data = shortcase()
        self.spec, self.ref, self.nets = load_case(self.data)
        self.plan = compile_plan(self.data, adaptive=True)
        self.profile = demonstration_profile(self.plan)
        self.net = self.nets[DEMO]
        self.tone = Tone(17696, "quick")
        self.setting = acquisition(self.spec, self.tone)

    def fake(self, fault=""):
        return Emulated(self.net, self.profile, fault=fault)

    def test_identity_read_only(self):
        for fault in ("wrong_device", "busy"):
            inst = self.fake(fault)
            with self.assertRaises(ValueError):
                run_protocol(self.plan, self.profile, inst)
            self.assertTrue(all(q.endswith("?") for q in inst.events))
            self.assertEqual(inst.bursts, 0)

    def test_bad_voltage_before_enable(self):
        inst = self.fake("wrong_voltage")
        with self.assertRaises(ValueError):
            acquire(Recorder(inst), self.setting)
        self.assertNotIn("OUTPUT1:STATE ON", inst.events)

    def test_interruption_while_enabled(self):
        inst = self.fake("interrupt")
        with self.assertRaises(KeyboardInterrupt):
            acquire(Recorder(inst), self.setting)
        self.assertEqual(inst.state["OUTPUT1:STATE"], "OFF")
        self.assertIn("ACQ:STOP", inst.events)
        self.assertEqual(inst.bursts, 1)

    def test_hot_fixture(self):
        inst = self.fake("hot")
        with self.assertRaisesRegex(ValueError, "already driven"):
            run_protocol(self.plan, self.profile, inst)
        self.assertEqual(inst.bursts, 0)

    def test_timeout_and_malformed_buffers(self):
        for fault, error in [
            ("timeout", TimeoutError),
            ("short", ValueError),
            ("clip", ValueError),
        ]:
            inst = self.fake(fault)
            with self.assertRaises(error):
                acquire(Recorder(inst), self.setting)
            self.assertEqual(inst.state["OUTPUT1:STATE"], "OFF")
            self.assertEqual(inst.bursts, 1)
        for t in ("", "{}", "{0,1}", "{" + ",".join(["NaN"] * 16384) + "}"):
            with self.assertRaises(ValueError):
                samples(t)

    def test_dropped_signal_and_stale_frames(self):
        for fault in ("missing", "stale"):
            inst = self.fake(fault)
            with self.assertRaises(ValueError):
                run_protocol(self.plan, self.profile, inst)
            self.assertEqual(inst.state["OUTPUT1:STATE"], "OFF")

    def test_modified_commands_are_not_executable(self):
        for k, x in (
            ("peak_v", 1.5),
            ("burst_cycles", 400000),
            ("hz", "42\nOUTPUT1:STATE ON"),
            ("samples", 100),
        ):
            corrupt = deepcopy(self.plan)
            corrupt["fixed"][0][k] = x
            corrupt["id"] = digest({a: b for a, b in corrupt.items() if a != "id"})
            with self.assertRaises(ValueError):
                verify_plan(corrupt)
        cmds = configuration(self.setting)
        self.assertIn("SOUR1:BURS:NOR 1", cmds)
        self.assertNotIn("OUTPUT1:STATE ON", cmds)

    def test_profile_and_expiration(self):
        validate(self.plan, self.profile, False)
        with self.assertRaises(ValueError):
            validate(self.plan, self.profile)
        with self.assertRaises(ValueError):
            validate(self.plan, {**self.profile, "host": "8.8.8.8"})
        with self.assertRaises(ValueError):
            validate(self.plan, {**self.profile, "systematic": float("nan")}, False)
        with self.assertRaises(ValueError):
            validate(self.plan, {**self.profile, "valid_until": "2020-01-01"}, False)

    def test_wrong_arm_never_connects(self):
        profile = {
            **self.profile,
            "host": "192.168.3.10",
            "lab": "north",
            "asset": "instrument1",
            "dut": "unit1",
            "fixture": "fixture1",
            "operator": "operatora",
            "idn": "Red,Pitaya,003",
            "calibration": "abc123",
        }
        self.assertTrue(arm_code(self.plan, profile).startswith("ARM-"))
        with tmp() as d, patch("nullbench.rp.TCP") as tcp:
            with self.assertRaises(ValueError):
                capture(self.plan, profile, Path(d) / "run", arm="no")
            tcp.assert_not_called()

    def test_measurement_roundtrip_and_resume(self):
        with tmp() as folder:
            dst = Path(folder) / "job"
            inst = self.fake()
            result = capture(self.plan, self.profile, dst, fixture=inst)
            self.assertTrue(inst.closed)
            self.assertEqual(result["derived"]["outcome"], "witness")
            self.assertEqual(inst.state["OUTPUT1:STATE"], "OFF")
            for r in result["derived"]["readings"]:
                self.assertAlmostEqual(r["gain"], abs(voltage(self.net, r["tone"]["hz"])), places=3)
            no_new = self.fake()
            self.assertEqual(capture(self.plan, self.profile, dst, fixture=no_new), result)
            self.assertFalse(no_new.events)
            with self.assertRaises(ValueError):
                fixed_from_capture(self.data, dst)
            p = fixed_from_capture(self.data, dst, allow_synthetic=True)
            self.assertEqual(p["mode"], "regression")
            self.assertEqual(len(p["fixed"]), 5)
            bad = deepcopy(result)
            bad["derived"]["outcome"] = "pass"
            save(dst / "result.json", bad)
            with self.assertRaisesRegex(ValueError, "raw replay"):
                inspect_capture(dst)

    def test_partial_job_does_not_retrigger(self):
        with tmp() as folder:
            dst = Path(folder) / "job"
            inst = self.fake("interrupt")
            with self.assertRaises(KeyboardInterrupt):
                capture(self.plan, self.profile, dst, fixture=inst)
            self.assertTrue(inst.closed)
            self.assertTrue((dst / "intent.json").exists())
            other = self.fake()
            with self.assertRaisesRegex(ValueError, "incomplete"):
                capture(self.plan, self.profile, dst, fixture=other)
            self.assertFalse(other.events)

    def test_tcp_framing(self):
        io = object.__new__(TCP)
        io.sock = MagicMock()
        io.reader = MagicMock()
        io.reader.readline.return_value = b"OFF\r\n"
        self.assertEqual(io.transact("OUTPUT1:STATE?"), "OFF")
        io.sock.sendall.assert_called_once_with(b"OUTPUT1:STATE?\r\n")
        io.reader.readline.return_value = b"OFF"
        with self.assertRaises(ValueError):
            io.transact("OUTPUT1:STATE?")
        io.close()

    def test_portable_replay(self):
        original = {"verdict": "fail", "readings": [0.12345678, 1]}
        self.assertTrue(
            same_reduction(original, {"verdict": "fail", "readings": [0.123456780000001, 1]})
        )
        for different in [
            {"verdict": "pass", "readings": [0.12345678, 1]},
            {"verdict": "fail", "readings": [0.123457, 1]},
            {"verdict": "fail", "readings": [0.12345678, True]},
        ]:
            self.assertFalse(same_reduction(original, different))

    def test_confirmation_pairing(self):
        plan = compile_plan(self.data, {**initial(self.data), "added": [self.tone.to_dict()]})
        readings = [dict(tone=t.to_dict(), verdict="pass") for t in self.spec.legacy]
        runs = {}
        for lab in ("a", "b"):
            for role in ("dut", "control"):
                p = {
                    **self.profile,
                    "lab": lab,
                    "asset": "sn" + lab,
                    "role": role,
                    "dut": role + "serial" + (lab if role == "control" else ""),
                    "fixture": "jig" + lab,
                    "calibration": "cal" + lab,
                    "operator": "tech" + lab,
                }
                rows = [
                    *readings,
                    dict(
                        tone=self.tone.to_dict(),
                        verdict="pass" if role == "control" else "fail",
                        gain=0.997 if role == "control" else 0.57,
                        guard=0.012,
                    ),
                ]
                rows = [
                    {**v, "fits": [{"waveform_id": lab + role + str(i)}]}
                    for i, v in enumerate(rows)
                ]
                m = dict(profile=p, plan=plan, source="instrument")
                q = dict(
                    derived={"outcome": "witness" if role == "dut" else "pass", "readings": rows},
                    traffic=lab + role,
                )
                runs[lab + role] = (m, q)
        # Test only the metadata decision with fabricated records, never write
        # or submit these objects as if they were evidence.
        with (
            patch("nullbench.rp.inspect_capture", side_effect=runs.get),
            patch("nullbench.field.inspect_capture", side_effect=runs.get),
        ):
            self.assertEqual(
                verified_extension(self.data, initial(self.data), list(runs))["suite"]["added"],
                [self.tone.to_dict()],
            )
            evidence = confirm(list(runs))["agreement"]
            self.assertEqual(evidence[0]["direction"], "low")
            b_readings = runs["bdut"][1]["derived"]["readings"]
            for gain, reason in [
                (1.1, "opposite"),
                (0.20, "do not overlap"),
                (0.93, "overlaps specification"),
            ]:
                with (
                    patch.dict(b_readings[-1], {"gain": gain}),
                    self.assertRaisesRegex(ValueError, reason),
                ):
                    confirm(list(runs))
            with (
                patch.dict(runs["bcontrol"][0]["profile"], {"dut": "controlseriala"}),
                self.assertRaisesRegex(ValueError, "distinct control"),
            ):
                confirm(list(runs))
            runs["adut"][0]["source"] = "synthetic"
            with self.assertRaisesRegex(ValueError, "synthetic"):
                confirm(list(runs))
            runs["adut"][0]["source"] = "instrument"
            runs["adut"][0]["profile"]["operator"] = "techb"
            runs["acontrol"][0]["profile"]["operator"] = "techb"
            with self.assertRaisesRegex(ValueError, "independent"):
                confirm(list(runs))
