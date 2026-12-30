"""Behavior at the trace, capture, UI and measurement boundaries."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib.util
import io
import unittest
import zipfile
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from nullbench.model import canonical, decode, digest, read, voltage
from nullbench.search import replay
from tests.test_core import tmp
from tools import (
    driver_trial,
    impedance,
    long_trial,
    precision_trial,
    resonance_trial,
    trace_host,
    trace_trial,
)
from tools.driver_policy import grade
from tools.fixed_trace import plan
from tools.locate import check
from tools.next_probe import context
from tools.trace_cases import demo, ridge
from tools.trace_delivery import export, solve
from tools.trace_io import (
    append,
    as_csv,
    assemble,
    capture_rows,
    collection_tones,
    from_capture,
    json_bytes,
    load,
    parse_csv,
    recommended,
    template,
    write_files,
)
from tools.trace_lab import inline, view

NUMPY = importlib.util.find_spec("numpy") is not None


class Interchange(unittest.TestCase):
    def setUp(self):
        values = template()
        self.deck = values["reference.cir"]
        self.csv = values["readings.csv"]

    def test_deck_and_csv(self):
        d = assemble(self.deck, self.csv)
        self.assertEqual(len(d["spec"]["legacy"]), 8)
        self.assertEqual(as_csv(parse_csv(self.csv)), self.csv)
        self.assertEqual(len(context(d)[2]), 8)
        with tmp() as wd:
            root = Path(wd)
            write_files(root, {k: v.encode() for k, v in template().items()})
            self.assertEqual(load(root), d)
            with self.assertRaises(ValueError):
                write_files(root, {"reference.cir": b"changed", "extra.json": b"{}"})
            self.assertFalse((root / "extra.json").exists())

    def test_reject_invalid_csv(self):
        h = "hz,recipe,real,imag,radius\n"
        for row in (
            "0100,q,0,0,0",
            "100,q,NaN,0,1",
            "100,q,1e500,0,.01",
            "100,q,.4,.2",
            "1100,q,.5,1,,",
            "2300,=x,.1,0,.1",
            "100.4,q,.3,.4,.5",
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                parse_csv(h + row)
        with self.assertRaises(ValueError):
            parse_csv(h.lower().replace("imag", "phase") + "200,q,0,0,.1")

    def test_deck_is_declarative(self):
        for deck in [
            self.deck + "\n.control",
            self.deck.replace(".end", ".include extra.net"),
            self.deck.replace("Vin in 0 AC 1", "Vbias out 0 3"),
            self.deck.replace("* band ", "* unknown "),
        ]:
            with self.assertRaises(ValueError):
                assemble(deck, self.csv)
        d = assemble(self.deck, self.csv)
        d["spec"]["bands"][0]["maximum"] = 2
        with self.assertRaises(ValueError):
            assemble(self.deck, self.csv, spec=d["spec"])

    def test_strict_contract(self):
        d = demo()
        for fn in (
            lambda x: x["prior"].update(binding="changed"),
            lambda x: x["readings"].reverse(),
            lambda x: x.update(source_hz=True),
            lambda x: x.update(mode="any"),
            lambda x: x["readings"].pop(),
            lambda x: x["readings"][0].update(radius=0),
            lambda x: x["readings"][0].update(recipe="fine"),
            lambda x: x["domain"].update(r=[30, 2]),
            lambda x: x["readings"].append(x["readings"][0]),
        ):
            q = deepcopy(d)
            fn(q)
            with self.assertRaises(ValueError):
                context(q)

    def test_inline_untrusted_text(self):
        msg = "</script><script>1</script>&\u2028"
        self.assertNotIn("<", inline(msg))
        self.assertEqual(decode(inline(msg)), msg)
        d = demo()
        d["readings"][0].update(real=0.5)
        d["spec"]["title"] = msg
        from nullbench.model import Spec
        from nullbench.search import binding

        d["prior"]["binding"] = binding(Spec.parse(d["spec"]), d["reference"])
        page = view(solve(d))
        self.assertEqual(page.count("<script"), 2)
        self.assertNotIn(msg, page)

    def test_different_spec_is_not_silently_accepted(self):
        d = demo()
        d["spec"]["recipes"][0]["guard"] *= 2
        with self.assertRaisesRegex(ValueError, "suite"):
            solve(d)


class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = demo(0.00025)
        cls.items = solve(cls.data)

    def test_regression_keeps_prior(self):
        case = self.items["case.json"]
        prior = self.items["prior.json"]
        proposed = self.items["candidate.suite.json"]
        self.assertEqual(prior["added"], proposed["added"][:-1])
        self.assertEqual(prior["legacy"], proposed["legacy"])
        self.assertEqual(replay(case, prior, ridge()[1])["verdict"], "pass")
        self.assertEqual(replay(case, proposed, ridge()[1])["verdict"], "fail")
        self.assertEqual(replay(case, proposed, case["reference"])["verdict"], "pass")
        d = self.items["dispatch.json"]
        self.assertFalse(d["hardware_enabled"] or d["field_confirmed"])
        self.assertEqual(d["price_us"] + d["installed_cost_us"], d["batch_us"])

    def test_export_resume_verify_and_refuse_tampering(self):
        with tmp() as wd:
            out = Path(wd) / "run"
            page = view(self.items)
            export(out, self.items, page)
            timestamp = (out / "receipt.json").stat().st_mtime_ns
            export(out, self.items, page)
            self.assertEqual(timestamp, (out / "receipt.json").stat().st_mtime_ns)
            self.assertEqual(digest(check(out)), digest(self.items))
            p = out / "dispatch.json"
            p.write_text("{}")
            with self.assertRaises(ValueError):
                export(out, self.items, page)
            with self.assertRaises(ValueError):
                check(out)
            receipt = read(out / "receipt.json")
            receipt["files"][p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
            (out / "receipt.json").write_bytes(json_bytes(receipt))
            with self.assertRaisesRegex(ValueError, "regenerated"):
                check(out)

    def test_no_regression_on_unknown(self):
        d = demo()
        d["readings"][1]["real"] = 0
        files = solve(d)
        self.assertNotIn("candidate.suite.json", files)
        self.assertFalse(files["dispatch.json"]["commands"])
        self.assertEqual(files["dispatch.json"]["purpose"], "hold")

    def test_past_exploration_is_remeasured(self):
        data = demo()
        p = plan(data)
        t = recommended(p)[0]
        z = voltage(ridge()[1], t.hz)
        d = append(data, p, [dict(**t.to_dict(), real=z.real, imag=z.imag, radius=0.012)])
        items = solve(d)
        q = items["proof.json"]
        self.assertTrue(q["action"])
        self.assertEqual(len(collection_tones(d, q)), 9 + len(recommended(q)))
        self.assertEqual(items["dispatch.json"]["remeasured"], [t.to_dict()])
        self.assertIn(t.to_dict(), items["collection.suite.json"]["added"])
        self.assertNotIn(t.to_dict(), items["candidate.suite.json"]["added"])
        readings = d["readings"][:]
        for r in recommended(q):
            z = voltage(ridge()[1], r.hz)
            readings.append(dict(**r.to_dict(), real=z.real, imag=z.imag, radius=0.012))
        with patch("tools.trace_io.capture_rows", return_value=(readings, "synthetic")):
            fresh, src = from_capture(d, q, [items["trace-part1.plan.json"]], ["mock"])
        self.assertEqual(src, "synthetic")
        self.assertEqual(fresh["readings"], readings)
        r = solve(fresh)
        self.assertEqual(r["dispatch.json"]["purpose"], "confirmation")
        self.assertEqual(len(r["trace-part1.plan.json"]["fixed"]), 9)
        self.assertEqual(len(r["candidate.suite.json"]["added"]), 5)

    def test_invalid_capture_or_control(self):
        plan = self.items["trace-part1.plan.json"]
        with tmp() as wd:
            root = Path(wd)
            with self.assertRaises(ValueError):
                capture_rows(root, plan)
            for name in ["intent.json", "result.json", "traffic.json.gz"]:
                (root / name).write_bytes(b"")
            marker = dict(plan=plan, profile=dict(role="control"), source="synthetic")
            with patch("tools.trace_io.inspect_capture", return_value=(marker, {})):
                with self.assertRaisesRegex(ValueError, "role"):
                    capture_rows(root, plan)
            with self.assertRaisesRegex(ValueError, "single"):
                from_capture(self.data, self.items["proof.json"], [plan, plan], [root, root])

    def test_local_solver_only_accepts_text(self):
        for payload in (
            {"path": "file.cir"},
            {"deck": "...", "csv": 1},
            {"trace": "{}", "out": "/"},
            {"trace": "[]"},
        ):
            with self.assertRaises(ValueError):
                trace_host.resolve(payload)

    def test_local_workbench_download_and_followup(self):
        q = self.items["proof.json"]["action"]
        v = voltage(ridge()[1], q["hz"])
        extra = as_csv(
            [dict(hz=q["hz"], recipe=q["recipe"], real=v.real, imag=v.imag, radius=q["guard"])]
        )
        body = trace_host.resolve(dict(trace=canonical(self.data), more=extra))
        self.assertNotIn("simulation", body["board"])
        self.assertEqual(decode(body["board"]["files"]["dispatch.json"])["purpose"], "confirmation")
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(body["archive"]))) as bundle:
            self.assertEqual(
                set(bundle.namelist()), set(body["board"]["files"]) | {"receipt.json", "Trace.html"}
            )
            for k, v in body["board"]["files"].items():
                self.assertEqual(v.encode(), bundle.read(k))
            self.assertIn(b"connect-src 'none'", bundle.read("Trace.html"))

    def test_local_requests_reject_third_party_origins(self):
        from email.message import Message
        from unittest.mock import Mock

        h = object.__new__(trace_host.Local)
        h.server = SimpleNamespace(authority="127.0.0.1:8576")
        h.client_address = ("127.0.0.1", 3549)
        h.path = "/solve"
        h.headers = Message()
        h.headers["Host"] = h.server.authority
        h.headers["Origin"] = "http://" + h.server.authority
        h.headers["Content-Type"] = "application/json"
        h.headers["X-Nullbench"] = "trace"
        h.headers["Content-Length"] = "2"
        h.reply = Mock()
        for name, bad in [
            ("Origin", "null"),
            ("Host", "localhost"),
            ("Content-Length", "999999"),
            ("Content-Type", "text/plain"),
            ("X-Nullbench", ""),
        ]:
            old = h.headers[name]
            h.headers.replace_header(name, bad)
            h.do_POST()
            self.assertIn(h.reply.call_args.args[0], (403, 413))
            h.headers.replace_header(name, old)
        h.rfile = io.BytesIO(b"{}")
        with patch.object(trace_host, "resolve", return_value={"tested": True}):
            h.do_POST()
        self.assertEqual(h.reply.call_args.args[0], 200)
        h.headers["Host"] = h.server.authority
        h.do_POST()
        self.assertEqual(h.reply.call_args.args[0], 403)


class Measurements(unittest.TestCase):
    def test_coherence_and_guards(self):
        for v, q, status in [
            (3, 0.8, "unusable"),
            (3.1, 0.97, "uncertain"),
            (2.9, 0.95, "pass"),
            (3.100001, 0.98, "fail"),
        ]:
            self.assertEqual(grade([v, 0, q], 1), status)

    def test_impedance_order_and_guard(self):
        readings = impedance.example()
        d = impedance.assess(readings, method="gaps", research=True)
        self.assertEqual(d["next_hz"], 40)
        for v, expected in [(3.1, "no_decision"), (4, "observed_failure")]:
            trace = [dict(x, real_ohm=1, imag_ohm=0, coherence=1) for x in readings]
            trace.append(dict(hz=40, real_ohm=v, imag_ohm=0, coherence=1))
            result = impedance.assess(trace, maximum=3, guard=0.1, method="gaps", budget=1)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["additional_us"], 500000)
        with self.assertRaises(ValueError):
            impedance.assess(readings + readings, method="gaps", research=True)

    @unittest.skipUnless(NUMPY, "optional NumPy for impedance fits")
    def test_all_impedance_choices_regenerated(self):
        with contextlib.redirect_stdout(io.StringIO()):
            response = resonance_trial.aggregate(full=True)
        self.assertEqual(response["transfer"]["methods"]["rational"]["hits"], 14)

    def test_impedance_results(self):
        with contextlib.redirect_stdout(io.StringIO()):
            first = driver_trial.aggregate(driver_trial.ROOT)
            adaptive = resonance_trial.aggregate()
        self.assertEqual(first["transfer"]["methods"]["inverse"]["fail"], 2)
        r = adaptive["transfer"]
        self.assertEqual(r["counts"]["eligible"], 35)
        self.assertEqual(r["methods"]["rational"]["both"], 7)
        self.assertEqual(r["methods"]["rational"]["probes"], 203)
        self.assertEqual(r["methods"]["gaps"]["hits"], 3)

    def test_long_recording_transfer(self):
        with contextlib.redirect_stdout(io.StringIO()):
            r = long_trial.aggregate(full=NUMPY)
        self.assertEqual(r["counts"]["groups"], 7)
        self.assertEqual(r["counts"]["primary_missed_existing"], 0)
        self.assertEqual(r["near_peak"]["rational"]["repeat"][-1], 1)
        self.assertEqual(r["near_peak"]["adaptive"]["repeat"][-1], 2)
        self.assertEqual(r["near_peak"]["gaps"]["repeat"][-1], 0)
        self.assertTrue(all(v["purchases"] == 56 for v in r["methods"].values()))

    def test_graph_transfer_counts(self):
        with contextlib.redirect_stdout(io.StringIO()):
            a = trace_trial.present(trace_trial.ROOT)
            b = precision_trial.aggregate(precision_trial.ROOT)
        self.assertEqual(
            a["conditions"]["standard"]["methods"]["inverse"]["detection_by_purchase"],
            [14, 21, 24, 24],
        )
        self.assertEqual(a["audit"]["differences"] + a["audit"]["price_disagreements"], 0)
        self.assertEqual(b["modified"]["status"], {"optimal": 14, "bounded": 2})
        self.assertEqual(b["controls"]["verified"], 0)
