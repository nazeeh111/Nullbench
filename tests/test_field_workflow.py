"""CSV routing, permanent regressions, unhappy paths and disarmed delivery."""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from nullbench.model import decode, digest, read
from tools import field_meter, field_pack, fieldcheck
from tools import field_monitor as bench
from tools.field_source import Archive, encode, publish


class Monitor(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.scratch.cleanup)
        self.work = Path(self.scratch.name).resolve()
        self.folder = self.work / "evidence"
        self.model = fieldcheck.model()
        self.data = bench.example()

    def send(self, action, key, check=False):
        return bench.submit(action, self.folder, self.data[key], self.model, check)

    def chain(self):
        return [
            self.send(a, k)
            for a, k in zip(("predict", "confirm", "retest"), self.data, strict=True)
        ]

    def test_chain_and_retry(self):
        claim, a, b = self.chain()
        self.assertEqual(a["regression"], b["regression"])
        self.assertEqual(
            [claim["signal"]["at"], a["verdict"], b["verdict"]], [7, "shortfall", "shortfall"]
        )
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        self.assertEqual([claim, a, b], self.chain())
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})
        self.assertEqual(len(before), 3)
        self.assertTrue(
            all(b"DEMO" not in body and b"discharge_id" not in body for body in before.values())
        )
        self.assertFalse(a["regression"]["armed"])

    def test_altered_acquisition_keeps_original(self):
        self.chain()
        self.data["signal.csv"] = self.data["signal.csv"].replace(b"DEMO,0", b"OTHER,0")
        with self.assertRaises(ValueError):
            self.send("predict", "signal.csv")
        self.data["assay.csv"] = self.data["assay.csv"].replace(b",3111", b",3511")
        with self.assertRaises(ValueError):
            self.send("confirm", "assay.csv")
        self.assertEqual(bench.log(self.folder, self.model)[0][1]["verdict"], "shortfall")

    def test_unpaired_or_late_assay(self):
        claim = self.send("predict", "signal.csv")
        for old, new in (
            (b"D9", b"D10"),
            (b"DEMO", b"DEMO2"),
            (b",9,", b",7,"),
            (b"D8", b""),
            (b"3111", b"-3"),
        ):
            with self.assertRaises(ValueError):
                bench.confirmation(claim, self.data["assay.csv"].replace(old, new))
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_cannot_promote_on_noise(self):
        self.send("predict", "signal.csv")
        self.data["assay.csv"] = self.data["assay.csv"].replace(b"3078", b"3200")
        result = self.send("confirm", "assay.csv")
        self.assertEqual(result["verdict"], "hold")
        self.assertIsNone(result["regression"])
        with self.assertRaises(ValueError):
            self.send("retest", "repeat.csv")

    def test_strict_integer_guard(self):
        self.assertEqual(bench.decision(4000000, [3164000] * 3), "hold")
        self.assertEqual(bench.decision(4000000, [3163999] * 3), "shortfall")
        self.assertEqual(bench.decision(4000000, [3236000] * 3), "above")
        self.assertEqual(bench.decision(4000000, [3235999] * 3), "hold")
        self.assertEqual(bench.decision(4000000, [3300000, 3300000, 2900000]), "hold")

    def test_malformed_spectra(self):
        s = self.data["signal.csv"]
        for bad in (
            s + b"DEMO,3,31.6,0.001\n",
            s.replace(b"31.6,", b"31.6001,"),
            s.replace(b",7,", b",8,"),
            s.replace(b"10000", b"0"),
            s.replace(b",0,", b",-1,"),
            s.replace(b"DEMO", b"=1+1"),
            s.replace(b"DEMO", b""),
            s.replace(b"DEMO", b"other", 1),
            s[:-73],
            b"\x00",
        ):
            with self.assertRaises(ValueError):
                bench.proposal(bad, self.model)

    def test_nonfinite_and_overflow(self):
        for s in ("1e9999", "nan", "inf", "1.2.3", "", "100001", "-100001", "1" * 60):
            with self.assertRaises(ValueError):
                bench.number(s, 1000)
        self.assertEqual(bench.number("4.5", 1), 4)
        self.assertEqual(bench.number("3.5", 1), 4)

    def test_nondestructive_check_mode(self):
        with self.assertRaises(ValueError):
            self.send("predict", "signal.csv", True)
        self.assertFalse(self.folder.exists())
        self.chain()
        (self.folder / "000001.json").unlink()
        with self.assertRaises(ValueError):
            bench.log(self.folder, self.model)

    def test_tamper_with_recomputed_identity(self):
        self.chain()
        target = self.folder / "000002.json"
        d = read(target)
        d["content"]["regression"]["criterion_pct"] = 70
        d["identity"] = digest(d["content"])
        target.write_bytes(encode(d))
        with self.assertRaises(ValueError):
            bench.log(self.folder, self.model)

    def test_same_visits_new_discharge_id(self):
        self.chain()
        changed = self.data["repeat.csv"].replace(b",D", b",NEW")
        with self.assertRaises(ValueError):
            bench.submit("retest", self.folder, changed, self.model)

    def test_discharge_replay_cannot_change_visit(self):
        self.send("predict", "signal.csv")
        self.send("confirm", "assay.csv")
        self.data["repeat.csv"] = self.data["repeat.csv"].replace(b"D11", b"D0")
        with self.assertRaises(ValueError):
            self.send("retest", "repeat.csv")

    def test_foreign_path(self):
        self.chain()
        link = self.work / "alias"
        try:
            link.symlink_to(self.folder, target_is_directory=True)
        except OSError:
            self.skipTest("test fixture cannot create a symbolic link")
        with self.assertRaises(ValueError):
            bench.log(link, self.model)
        with self.assertRaises(ValueError):
            bench.path_guard(Path("case") / ".." / "case")

    def test_full_command_line(self):
        def invoke(*argv):
            stdout = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(io.StringIO()):
                outcome = fieldcheck.main([str(v) for v in argv])
            return outcome, stdout.getvalue()

        for command, (key, raw) in zip(
            ("predict", "confirm", "retest"), self.data.items(), strict=True
        ):
            f = self.work / key
            f.write_bytes(raw)
            self.assertEqual(invoke(command, f, self.folder)[0], 0)
            self.assertEqual(invoke(command, f, self.folder, "--check")[0], 0)
        result, text = invoke("history", self.folder)
        self.assertEqual(result, 0)
        self.assertEqual(decode(text)["entries"], ["needs-assay", "shortfall", "shortfall"])
        self.assertEqual(invoke("confirm", self.work / "signal.csv", self.folder)[0], 2)

    def test_catalog_mismatch_never_falls_back_to_network(self):
        a = Archive("ims", self.work)
        key = next(iter(a.prefix))
        with self.assertRaises(ValueError):
            a.get(key)
        with self.assertRaises(ValueError):
            a.get("../secret")
        (self.work / key).write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            a.get(key)
        with self.assertRaises(ValueError):
            a.verify(key, b"wrong")

    def test_publication_is_write_once(self):
        p = self.work / "report.json"
        publish(p, {"value": 2})
        with self.assertRaises(ValueError):
            publish(p, {"value": 3})
        with self.assertRaises(ValueError):
            publish(p, {"value": True}, True)
        self.assertEqual(read(p), {"value": 2})


class Meter(unittest.TestCase):
    def test_no_physical_driver_in_recipe(self):
        job = bench.request(fieldcheck.model())
        self.assertFalse(job["armed"])
        self.assertEqual(job["frequencies_millihz"], [10000000, 31600])
        self.assertNotIn("address", job)

    def test_columns_follow_mounting(self):
        self.assertEqual(field_meter.channel_order(3, [1, 2]), [4, 0, 2, 5, 1, 3])
        with self.assertRaises(ValueError):
            field_meter.channel_order(2, [2, 3])
        with self.assertRaises(ValueError):
            field_meter.signal("0.1 " * 7)
        with self.assertRaises(ValueError):
            field_meter.signal("32.001 " * 8)
        self.assertEqual(field_meter.signal("0.010 -0.001 " * 4), [10, -1] * 4)

    def test_no_unused_waveform_in_pack(self):
        files = field_pack.pack()
        self.assertEqual(set(files), {"Fieldcheck.pyz", "Fieldcheck.html"})
        with zipfile.ZipFile(io.BytesIO(files["Fieldcheck.pyz"])) as z:
            self.assertEqual(z.read("example/Fieldcheck.html"), files["Fieldcheck.html"])
            self.assertEqual(
                sorted(k for k in z.namelist() if k.endswith(".csv")),
                ["example/assay.csv", "example/repeat.csv", "example/signal.csv"],
            )
            self.assertTrue(
                all(
                    not k.endswith(".mat") and not k.startswith("/") and ".." not in k
                    for k in z.namelist()
                )
            )
            self.assertTrue(all(b"DEMO" in z.read(k) for k in z.namelist() if k.endswith(".csv")))
            self.assertEqual(decode(z.read("example/two-tone.json"))["rule"], fieldcheck.model())
