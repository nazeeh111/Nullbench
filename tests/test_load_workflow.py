"""Program pricing, export, waveform evidence and append-only replay."""

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from nullbench.model import decode, digest, read
from tools import load_agent, load_bench, load_cases, load_plan, loadline


class Delivery(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)

    def call(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return loadline.main(list(map(str, args)))

    def test_read_only_on_conflict(self):
        path = self.tmp / "lab"
        self.call("--example", "divider", "--out", path)
        before = {p.name: p.read_bytes() for p in path.iterdir()}
        self.call("--example", "divider", "--out", path, "--check")
        with self.assertRaises(SystemExit):
            self.call("--example", "double", "--out", path)
        self.assertEqual(before, {p.name: p.read_bytes() for p in path.iterdir()})
        out = self.tmp / "result"
        self.call(path, "--out", out)
        self.call(path, "--out", out, "--check")
        r = read(out / "report.json")
        self.assertTrue(r["external"])
        self.assertFalse(r["program"]["armed"])
        self.assertFalse((out / "suite.json").exists())
        (out / "program.json").write_text("{}")
        with self.assertRaises(SystemExit):
            self.call(path, "--check", "--out", out)
        with self.assertRaises(SystemExit):
            self.call(path, "--emulate", "--out", out)

    def test_no_challenge_for_drift(self):
        out = self.tmp / "held"
        self.call("--case", "unstable", "--out", out)
        self.assertEqual(read(out / "report.json")["status"], "fixture-hold")
        self.assertFalse((out / "program.json").exists())
        self.assertFalse((out / "index.template.json").exists())
        self.assertNotIn(b"<script src=", (out / "Loadline.html").read_bytes())

    def test_unsafe_input_and_paths(self):
        f = self.tmp / "bad.cir"
        f.write_text("R1 in out 300\nR2 out 0 100\n.control\nquit\n.endc\n.end\n")
        with self.assertRaises(SystemExit):
            self.call(f, "--out", self.tmp / "results")
        p = self.tmp / "outside"
        p.write_text("untouched")
        (self.tmp / "out").mkdir()
        (self.tmp / "out" / "x").symlink_to(p)
        with self.assertRaises(ValueError):
            loadline.release(self.tmp / "out", {"y": b"1", "x": b"2"})
        self.assertEqual(p.read_text(), "untouched")
        self.assertFalse((self.tmp / "out" / "y").exists())

    def test_custom_discovery(self):
        net = [["R1", "in", "out", 370], ["C1", "out", "0", 7.2e-9], ["R2", "out", "0", 420]]
        s, raw, p, search = load_cases.discover(net, [631, 4193, 8000, 17143, 52430])
        self.assertEqual(search["status"], "ready")
        self.assertEqual(len(search["tried"]), 16)
        self.assertEqual(search["case"], load_plan.parse(s, raw).identity())
        load_cases.assess(s, p, search["action"])


class Portability(unittest.TestCase):
    def test_hashes_cannot_hide_a_decision_change(self):
        from tools.load_review import ROOT, compare_graphs

        reference = read(ROOT / "graphs.json")
        accepted = read(ROOT / "numeric-variants.json")
        self.assertEqual(compare_graphs(reference, reference, accepted), 0)
        copy12 = copy.deepcopy(reference)
        copy12.pop("spice")
        for entry in accepted["alternates"]:
            current = copy12["graphs"][entry["index"]]["conditions"][entry["task"]]
            current.update(case=entry["case"], proof=entry["proof"])
        self.assertEqual(digest(copy12), accepted["alternate"])
        self.assertEqual(compare_graphs(copy12, reference, accepted), 5)
        current["proof"] = "0" * 64
        with self.assertRaises(ValueError):
            compare_graphs(copy12, reference, accepted)
        current.update(proof=entry["proof"], fixed="ready")
        with self.assertRaises(ValueError):
            compare_graphs(copy12, reference, accepted)


class Bench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s, raw, cls.pair = load_cases.demo()
        cls.c = load_plan.parse(cls.s, raw)
        cls.p = load_bench.compile_program(cls.c, load_plan.plan(cls.c))

    def receipt(self, n):
        ix = load_bench.capture_index(self.p)
        ix.update(
            run=f"site-{n}",
            lab=f"lab-{n}",
            calibration=f"standard-{n}",
            actual_ohm="2400",
            ratio_real="1",
            ratio_imag="0",
            radius="0.00025",
        )
        values = []
        for i, v in enumerate(ix["frames"]):
            gain = 0.5 if v["phase"] != "loaded" else 0.466 if v["role"] == "control" else 0.409
            values.append(dict(real=str(gain), imag="0", frame=digest([i, n])))
        return dict(index=ix, source=load_bench.IMPORT, values=values)

    def test_simulator_faults(self):
        for fault in ("stale", "busy", "wrong_voltage", "clip", "short", "missing", "wrong_device"):
            with self.assertRaises(ValueError, msg=fault):
                load_bench.emulate(self.p, self.pair, fault=fault)
        with self.assertRaises(TimeoutError):
            load_bench.emulate(self.p, self.pair, fault="timeout")

    def test_real_frame_roundtrip(self):
        # Synthetic data cross the actual offline two-channel file interface.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)

            def write(row, data):
                (root / row["name"]).write_text(json.dumps(dict(ch1=data[0], ch2=data[1])))

            example = load_bench.emulate(self.p, self.pair, seed=89, observer=write)
            (root / "index.json").write_text(json.dumps(example["index"]))
            imported = load_bench.import_run(self.p, root)
            self.assertEqual(example["values"], imported["values"])
            grade = load_bench.grade(self.p, imported)
            self.assertEqual(grade["status"], "paired-rejection")
            self.assertFalse(grade["external_confirmation"])
            first, second = [root / x["name"] for x in example["index"]["frames"][:2]]
            second.write_bytes(first.read_bytes())
            with self.assertRaisesRegex(ValueError, "repeated"):
                load_bench.import_run(self.p, root)
            ix = example["index"]
            ix["frames"][0]["name"] = "../unexpected.json"
            with self.assertRaisesRegex(ValueError, "routing"):
                load_bench.validate_index(self.p, ix, load_bench.IMPORT)

    def test_receipt_rejection(self):
        for key, value in (
            ("radius", "0.01"),
            ("actual_ohm", "2500"),
            ("ratio_real", "0"),
            ("run", "replace"),
        ):
            r = self.receipt(1)
            r["index"][key] = value
            if key == "radius":
                self.assertEqual(load_bench.grade(self.p, r)["status"], "hold")
            else:
                with self.assertRaises(ValueError):
                    load_bench.grade(self.p, r)
        r = self.receipt(7)
        r["values"][0]["real"] = "0.42"
        self.assertEqual(load_bench.grade(self.p, r)["results"]["control"]["status"], "drift-hold")
        r = self.receipt(6)
        with self.assertRaises(ValueError):
            load_bench.grade({**self.p, "armed": True}, r)

    def test_append_only(self):
        prior = load_bench.empty_suite(self.s)
        a, b = self.receipt(3), self.receipt(4)
        x = load_bench.extend(self.s, prior, self.p, [a, b])
        self.assertEqual(prior["added"], [])
        self.assertEqual(x["legacy"], prior["legacy"])
        extra = self.receipt(5)
        self.assertEqual(load_bench.replay(self.c, x, [(self.p, extra)])["dut"]["outcome"], "fail")
        extra["values"][1]["frame"] = a["values"][0]["frame"]
        with self.assertRaises(ValueError):
            load_bench.replay(self.c, x, [(self.p, extra)])
        for bad in (
            a,
            {**b, "source": load_bench.SOURCE},
            {**b, "index": {**b["index"], "lab": a["index"]["lab"]}},
        ):
            with self.assertRaises(ValueError):
                load_bench.extend(self.s, prior, self.p, [a, bad])
        y = copy.deepcopy(x)
        y["legacy"].pop()
        with self.assertRaises(ValueError):
            load_bench.history(self.s, y)
        with self.assertRaises(ValueError):
            load_bench.extend(self.s, x, self.p, [self.receipt(7), self.receipt(8)])

    def test_short_protocol(self):
        messages = io.StringIO()
        request = load_agent.request(io.StringIO('{"stop":true}\n'), messages)
        self.assertEqual(request(dict(step=1)), {"stop": True})
        self.assertEqual(decode(messages.getvalue()), dict(step=1))
        with self.assertRaises(ValueError):
            request({})
        a = load_agent.run(317, 1, policy=lambda state: dict(stop=True))
        self.assertEqual(load_agent.run(317, 1, prior=a), a)
        a["scores"][0]["events"][0]["request"] = "wrong"
        with self.assertRaises(ValueError):
            load_agent.run(317, 1, prior=a)
