"""Compile and check a trace decision and an append-only, disarmed bench handoff."""

from __future__ import annotations

from nullbench.batches import check_batch, offering
from nullbench.model import digest, load_case, require
from nullbench.plan import TARGET
from nullbench.search import replay
from tools.fixed_trace import plan, verify
from tools.next_probe import context
from tools.trace_audit import verify_points
from tools.trace_explain import report_card
from tools.trace_io import collection_tones, json_bytes, recommended, write_files

PURPOSE = {
    "guaranteed": "fixed",
    "sequence": "fixed",
    "retest": "confirmation",
    "discriminate": "exploration",
    "discriminate_and_test": "exploration",
    "example_only": "exploration",
    "none": "hold",
}


def case_for(data, report):
    assets = {f"example{i + 1}": w["example"] for i, w in enumerate(report.get("cuts", []))}
    case = dict(
        format="nullbench/1",
        spec=data["spec"],
        reference=data["reference"],
        builds=assets or {"nominal": data["reference"]},
    )
    load_case(case)
    return case


def compile_decision(data, report):
    """Fail separately on hardware limitations. A proof does not imply hardware support."""
    case = case_for(data, report)
    prior = data["prior"]
    info = report_card(data, report)
    s, _, installed, _, _ = context(data)
    action = recommended(report)
    require(report["role"] in PURPOSE, "unknown decision role")
    info.update(
        format="nullbench-trace-dispatch/1",
        input_id=digest(data),
        report_id=digest(report),
        purpose=PURPOSE[report["role"]],
        price_us=sum(s.cost(t) for t in action),
        commands=[t.to_dict() for t in action],
        target=TARGET,
        hardware_enabled=False,
        field_confirmed=False,
        prior_id=digest(prior),
        remeasured=[],
        plan_ids=[],
        batch_us=None,
        records=None,
        hardware_limit=None,
    )
    files = {"trace.json": data, "proof.json": report, "case.json": case, "prior.json": prior}
    if action:
        require(info["purpose"] != "hold", "inconsistent dispatch")
        extended = {**prior, "added": prior["added"] + info["commands"]}
        require(
            replay(case, extended, case["reference"])["verdict"] == "pass", "reference rejected"
        )
        require(
            extended["legacy"] + extended["added"] == [x.to_dict() for x in [*installed, *action]],
            "installed assertions changed",
        )
        files["candidate.suite.json"] = extended
        take = collection_tones(data, report)
        collect = {**prior, "added": [t.to_dict() for t in take[len(s.legacy) :]]}
        if collect != extended:
            files["collection.suite.json"] = collect
            info["remeasured"] = [t.to_dict() for t in take[len(installed) : -len(action)]]
        try:
            schedules = dict(offering(case, collect, "trace"))
        except ValueError as exc:
            info["hardware_limit"] = str(exc)
        else:
            batch = schedules["trace-batches.json"]
            parts = batch["parts"]
            info.update(
                plan_ids=[v["id"] for v in parts],
                batch_us=batch["cost_us"],
                records=sum(v["records"] for v in parts),
            )
            files.update(schedules)
    if report["role"] == "retest":
        from tools.stable_suite import handoff

        info["repeat"] = handoff(files)
    files["dispatch.json"] = info
    return files


def solve(data, limit=18, rounds=24):
    proposed = plan(data, limit=limit, rounds=rounds)
    verify(data, proposed)
    verify_points(data, proposed)
    return compile_decision(data, proposed)


def render_members(files, viewer=None):
    import hashlib

    contents = {name: json_bytes(payload) for name, payload in files.items()}
    if viewer is not None:
        contents["Trace.html"] = viewer.encode()
    manifest = dict(
        format="nullbench-trace-package/1",
        input_id=digest(files["trace.json"]),
        files={k: hashlib.sha256(v).hexdigest() for k, v in sorted(contents.items())},
    )
    contents["receipt.json"] = json_bytes(manifest)
    return contents


def check_batch_files(root, files):
    if "repeat-batches.json" in files:
        _, _, joined = check_batch(root / "repeat-batches.json")
        require(digest(joined) == digest(files["repeat.suite.json"]), "stable repeat plan changed")
    if "trace-batches.json" in files:
        _, _, joined = check_batch(root / "trace-batches.json")
        require(
            digest(joined)
            == digest(files.get("collection.suite.json", files["candidate.suite.json"])),
            "regression or order changed",
        )


def export(root, files, viewer=None):
    write_files(root, render_members(files, viewer))
    check_batch_files(root, files)
