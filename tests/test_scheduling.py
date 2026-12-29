from __future__ import annotations

import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from nullbench.batches import aggregate, check_batch, compile_files, describe
from nullbench.emulator import demonstration_profile
from nullbench.field import fixed_from_capture
from nullbench.model import digest, load_case, read, save
from nullbench.plan import compile_search, verify_plan
from nullbench.rp import validate
from nullbench.sandbox import trial
from tools.branch_contest import check_row, hide, make_record, truth
from tools.covering import optimize, verify
from tools.schedule import RecordPrice, records_rename

from .test_core import tmp

INSIDE = Path("output/sequence/interior")
BUNDLE = Path("output/variation/ladder/extend-batches.json")


def seal(plan):
    plan["id"] = digest({k: v for k, v in plan.items() if k != "id"})
    return plan


def captured(p, i):
    profile = demonstration_profile(p)
    measurements = []
    for j, row in enumerate(p["fixed"]):
        samples = [dict(waveform_id=digest([i, j, k])) for k in range(row["records"])]
        measurements.append(
            dict(tone=dict(hz=row["hz"], recipe=row["recipe"]), verdict="pass", fits=samples)
        )
    return (
        dict(source="synthetic", day="2026-12-29", plan=p, profile=profile),
        dict(derived=dict(readings=measurements)),
    )


class Schedule(unittest.TestCase):
    def test_all_published_batches(self):
        seen = 0
        for section in ("crossing", "sequence", "enumeration", "variation", "schedule", "batch"):
            for p in Path("output", section).rglob("*-batches.json"):
                batch, parts, suite = check_batch(p)
                info = describe(batch, parts, suite)
                self.assertLessEqual(max(m["records"] for m in batch["parts"]), 80)
                self.assertEqual(info["settings"], len(suite["added"]) + len(suite["legacy"]))
                self.assertFalse(info["network_access"])
                seen += 1
        self.assertGreater(seen, 60)

    def test_aggregate_requires_every_part(self):
        bundle, plans, suite = check_batch(BUNDLE)
        self.assertEqual(len(plans), 3)
        base = read("results/suites/ladder.json")
        pairs = [captured(p, i) for i, p in enumerate(plans)]
        with patch("nullbench.batches.inspect_capture", side_effect=lambda idx: pairs[idx]):
            run = lambda: aggregate(BUNDLE, [0, 1, 2], base)
            self.assertEqual(run()["outcome"], "pass")
            last = pairs[-1][1]["derived"]["readings"][-1]
            last["verdict"] = "fail"
            self.assertEqual(run()["outcome"], "witness")
            self.assertEqual(run()["failed_additions"], [last["tone"]])
            self.assertFalse(run()["paired_confirmation"])
            prior = deepcopy(base)
            prior["added"][-1]["hz"] -= 1
            with self.assertRaisesRegex(ValueError, "exact prefix"):
                aggregate(BUNDLE, [0, 1, 2], prior)
            first = pairs[0][1]["derived"]["readings"][0]
            first["verdict"] = "uncertain"
            self.assertEqual(run()["outcome"], "blocked")
            with self.assertRaisesRegex(ValueError, "complete capture"):
                aggregate(BUNDLE, [0, 1], base)
            with self.assertRaisesRegex(ValueError, "order"):
                aggregate(BUNDLE, [1, 0, 2], base)
            pairs[1][0]["source"] = "instrument"
            with self.assertRaisesRegex(ValueError, "changed source"):
                run()
            pairs[1][0]["source"] = "synthetic"
            pairs[1][0]["profile"]["asset"] = "other"
            with self.assertRaisesRegex(ValueError, "changed source"):
                run()
            pairs[1][0]["profile"]["asset"] = pairs[0][0]["profile"]["asset"]
            last["fits"][0]["waveform_id"] = first["fits"][0]["waveform_id"]
            with self.assertRaisesRegex(ValueError, "duplicate frame"):
                run()

    def test_download_handoff_and_preflight(self):
        data = read(INSIDE / "case.json")
        plan = read(INSIDE / "six.suite.json")
        with tmp() as t:
            out = Path(t) / "work"
            q = compile_files(data, plan, out)
            self.assertEqual(q, compile_files(data, plan, out))
            old = out / "fixed-batches.json"
            before = old.read_bytes()
            with self.assertRaisesRegex(ValueError, "conflicting"):
                compile_files(data, read(INSIDE / "four.suite.json"), out)
            self.assertEqual(old.read_bytes(), before)
            for field, new in [
                ("all_parts_required", False),
                ("cost_us", 0),
                ("max_records", 700),
                ("suite_id", "a" * 64),
            ]:
                save(old, {**q, field: new})
                with self.assertRaises(ValueError):
                    check_batch(old)
            q["parts"][0]["file"] = "../elsewhere.json"
            save(old, q)
            with self.assertRaisesRegex(ValueError, "order"):
                check_batch(old)

    def test_search_protocol_uses_prior(self):
        data = read(INSIDE / "case.json")
        four = read(INSIDE / "four.suite.json")
        p = compile_search(data, four)
        self.assertEqual(p["prior_id"], digest(four))
        self.assertEqual(p["max_calls"], 8)
        self.assertEqual([t.to_dict() for t in verify_plan(p)[1]], four["legacy"] + four["added"])
        with self.assertRaisesRegex(ValueError, "adaptive budget"):
            compile_search(data, four, max_calls=9)
        with self.assertRaisesRegex(ValueError, "adaptive budget"):
            compile_search(data, four, max_calls=True)
        for name, value in [("prior_id", "0" * 64), ("mode", "regression"), ("max_calls", 1.5)]:
            with self.assertRaises(ValueError):
                verify_plan(seal({**p, name: value}))
        p = read("output/installed/plans/duet.plan.json")
        self.assertEqual(p["max_calls"], 6)
        with self.assertRaisesRegex(ValueError, "insufficient"):
            validate(seal({**p, "max_calls": 7}), demonstration_profile(p), False)
        altered = deepcopy(p)
        altered["fixed"].pop()
        with self.assertRaisesRegex(ValueError, "installed suite"):
            verify_plan(seal(altered))

    def test_discovery_uses_the_correct_prior_for_extension(self):
        data = read(INSIDE / "case.json")
        prior = read(INSIDE / "four.suite.json")
        p = compile_search(data, prior)
        req, receipt = captured(p, 0)
        aft = prior["legacy"] + prior["added"] + [dict(hz=13246, recipe="quick")]
        receipt["derived"]["outcome"] = "witness"
        receipt["derived"]["readings"].append(dict(tone=aft[-1], verdict="fail"))
        with patch("nullbench.field.inspect_capture", return_value=(req, receipt)):
            with self.assertRaisesRegex(ValueError, "instrument"):
                fixed_from_capture(data, None, prior)
            with self.assertRaisesRegex(ValueError, "different installed"):
                fixed_from_capture(data, None, None, True)
            verified = fixed_from_capture(data, None, prior, True)
            self.assertEqual([t.to_dict() for t in verify_plan(verified)[1]], aft)
            receipt["derived"]["readings"][1]["verdict"] = "uncertain"
            with self.assertRaisesRegex(ValueError, "prerequisites"):
                fixed_from_capture(data, None, prior, True)

    def test_other_cost_metric_is_not_mislabeled(self):
        data = read(INSIDE / "case.json")
        spec, _, _ = load_case(data)
        menu = {"k": {"quick": [[12000, 13000, "fail"]], "fine": [[12100, 13500, "fail"]]}}
        q = optimize(RecordPrice(spec), menu, menu)
        self.assertEqual(verify(data["spec"], menu, menu, q, records=True), 2)
        with self.assertRaises(ValueError):
            verify(data["spec"], menu, menu, q)
        stored = records_rename(q, True)
        self.assertNotIn("minimum_us", stored)
        self.assertEqual(q, records_rename(stored, False))
        b = read("output/schedule/summary.json")
        self.assertEqual(b["totals"]["new_tests"], 153)
        self.assertEqual(b["totals"]["targets"], 2076)
        self.assertEqual(b["totals"]["actual_us"], 48791575)
        for k, entry in b["families"].items():
            self.assertEqual(entry["proof"]["lower_us"], entry["proof"]["paid_us"])
            self.assertEqual(entry["new_records"], entry["proof"]["minimum_new_records"])

    def test_replay_agent_and_reject_cheating(self):
        from tools.population import ROOT, inputs, keyset, load_grid

        d = next(inputs())
        model = hide(d)
        self.assertEqual(model.name, "blind")
        nets = keyset(d)
        g = load_grid(ROOT, d)
        key = next(k for k, q in g["rows"].items() if truth(d, q)["status"] == "counterexample")
        spec = truth(d, g["rows"][key])
        action = trial(model, nets[key], "edges", 17, False)
        record = make_record(d["spec"]["name"], key, spec, action, "ideal", "edges", 17)
        check_row(d, model, key, nets[key], spec, record, True)
        bad = deepcopy(record)
        bad["spent_us"] -= 1
        with self.assertRaisesRegex(ValueError, "incorrect episode"):
            check_row(d, model, key, nets[key], spec, bad)
