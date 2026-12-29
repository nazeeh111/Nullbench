"""Inspect, compile and replay a complete sequence of bounded capture plans.

Read-only with respect to instruments. This module never opens a device.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from .emulator import demonstration_profile
from .model import Tone, canonical, digest, load_case, read, require
from .plan import compile_plan, verify_plan
from .rp import MAX_RECORDS, inspect_capture, validate
from .search import replay
from .storage import put_once


def offering(data, suite, label="fixed"):
    """Retain ordering and repeat all of the original pass checks per part."""
    require(re.fullmatch("[a-z][a-z0-9_-]{0,46}", label), "invalid label")
    s, ref, _ = load_case(data)
    require(replay(data, suite, ref)["verdict"] == "pass", "reference rejected")
    require(suite["added"], "nothing added to the original suite")
    space = MAX_RECORDS - sum(s.recipe(t.recipe).records for t in s.legacy)
    require(space > 0, "original tests exhaust the capture limit")
    chunks = []
    used = 0
    for t in suite["added"]:
        needed = s.recipe(t["recipe"]).records
        require(needed <= space, "cannot capture this profile with the original checks")
        if not chunks or used + needed > space:
            chunks.append([])
            used = 0
        chunks[-1].append(t)
        used += needed
    parts = []
    for i, added in enumerate(chunks, 1):
        plan = compile_plan(data, {**suite, "added": added})
        validate(plan, demonstration_profile(plan), False)
        f = f"{label}-part{i}.plan.json"
        parts.append(
            dict(
                file=f,
                id=plan["id"],
                records=sum(t["records"] for t in plan["fixed"]),
                cost_us=sum(t["cost_us"] for t in plan["fixed"]),
                added=added,
            )
        )
        yield f, plan
    yield (
        label + "-batches.json",
        dict(
            format="nullbench-batches/1",
            all_parts_required=True,
            max_records=MAX_RECORDS,
            parts=parts,
            cost_us=sum(q["cost_us"] for q in parts),
            suite_id=digest(suite),
        ),
    )


def check_batch(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), "missing schedule")
    match = re.fullmatch(r"([a-z][a-z0-9_-]{0,46})-batches\.json", path.name)
    require(match, "expected a named *-batches.json")
    batch = read(path)
    require(
        set(batch)
        == {"format", "parts", "cost_us", "max_records", "all_parts_required", "suite_id"}
        and batch["format"] == "nullbench-batches/1"
        and batch["all_parts_required"] is True
        and batch["max_records"] == MAX_RECORDS
        and 1 <= len(batch["parts"]) <= 512,
        "unknown or incomplete schedule",
    )
    plans = []
    unique = set()
    base = None
    rows = []
    for i, item in enumerate(batch["parts"], 1):
        name = match[1] + f"-part{i}.plan.json"
        require(item["file"] == name, "changed part order or filename")
        f = path.with_name(name)
        require(f.is_file() and not f.is_symlink(), "missing or untrusted part")
        p = read(f)
        s, tests = verify_plan(p)
        validate(p, demonstration_profile(p), False)
        require(p["mode"] == "regression", "expected a fixed regression")
        signature = digest([p["spec"], p["binding"]])
        if base is None:
            base = signature
        require(base == signature, "different contract or control")
        additions = tests[len(s.legacy) :]
        require(additions and not unique.intersection(additions), "missing or repeated addition")
        unique.update(additions)
        row = dict(
            file=name,
            id=p["id"],
            records=sum(t["records"] for t in p["fixed"]),
            cost_us=sum(t["cost_us"] for t in p["fixed"]),
            added=[t.to_dict() for t in additions],
        )
        require(digest(row) == digest(item), "changed settings, price or records")
        rows.append(row)
        plans.append(p)
    joined = dict(
        format="nullbench-suite/1",
        binding=plans[0]["binding"],
        legacy=plans[0]["spec"]["legacy"],
        added=[t for x in rows for t in x["added"]],
    )
    require(
        batch["suite_id"] == digest(joined)
        and type(batch["cost_us"]) is int
        and batch["cost_us"] == sum(x["cost_us"] for x in rows),
        "combined suite or price changed",
    )
    return batch, plans, joined


def compile_files(case, suite, out):
    """Preflight the entire destination, then write plans before the schedule."""
    require(not out.is_symlink() and (not out.exists() or out.is_dir()), "invalid output directory")
    files = {"fixed.suite.json": suite, **dict(offering(case, suite))}
    contents = {name: (canonical(data) + "\n").encode() for name, data in files.items()}
    if out.is_dir():
        for f in out.iterdir():
            require(
                f.name in contents
                and not f.is_symlink()
                and f.is_file()
                and f.read_bytes() == contents[f.name],
                "conflicting prior file " + str(f),
            )
    for name, payload in contents.items():
        put_once(out / name, payload)
    batch, _, full = check_batch(out / "fixed-batches.json")
    require(digest(full) == digest(suite), "failed readback")
    return batch


def describe(batch, plans, suite):
    s, tests = verify_plan(plans[0])
    legacy = sum(s.cost(t) for t in tests[: len(s.legacy)])
    variable = sum(s.cost(Tone(**t)) for t in suite["added"])
    require(batch["cost_us"] == legacy * len(plans) + variable, "unexpected repeated setup")
    return dict(
        case=s.name,
        parts=len(plans),
        plan_ids=[p["id"] for p in plans],
        suite_id=digest(suite),
        settings=len(s.legacy) + len(suite["added"]),
        records=sum(row["records"] for row in batch["parts"]),
        additional_us=variable,
        repeated_original_us=legacy * (len(plans) - 1),
        total_us=batch["cost_us"],
        network_access=False,
    )


def aggregate(path, captures, prior=None):
    """Replay every capture and require the same provenance across all parts."""
    batch, plans, suite = check_batch(path)
    require(len(captures) == len(plans), "one complete capture is required for each listed part")
    if prior is None:
        prior = {**suite, "added": []}
    require(
        prior.keys() == suite.keys()
        and digest(prior) == digest({**suite, "added": suite["added"][: len(prior["added"])]}),
        "prior must be an exact prefix of this suite",
    )
    prior_count = len(prior["added"])
    waveform_ids = set()
    marker_id = None
    anchor = []
    more = []
    records = []
    for item, expected, folder in zip(batch["parts"], plans, captures, strict=True):
        marker, record = inspect_capture(folder)
        require(digest(marker["plan"]) == digest(expected), "wrong capture or order")
        profile = {k: v for k, v in marker["profile"].items() if k != "plan"}
        identity = digest([marker["source"], profile])
        if marker_id is None:
            marker_id = identity
        require(identity == marker_id, "changed source, unit, site, fixture, calibration or role")
        measurements = record["derived"]["readings"]
        require(
            [q["tone"] for q in measurements] == suite["legacy"] + item["added"],
            "partial acquisition",
        )
        frames = [fit["waveform_id"] for r in measurements for fit in r["fits"]]
        require(
            len(frames) == len(set(frames)) == item["records"]
            and not waveform_ids.intersection(frames),
            "duplicate frame or wrong capture size",
        )
        waveform_ids.update(frames)
        n = len(suite["legacy"])
        anchor.extend(measurements[:n])
        more.extend(measurements[n:])
        records.append(dict(plan=item["id"], receipt=digest(record), day=marker["day"]))

    def verdict(samples):
        values = {v["verdict"] for v in samples}
        return "fail" if "fail" in values else "uncertain" if "uncertain" in values else "pass"

    before = verdict(anchor + more[:prior_count])
    after = verdict(anchor + more)
    return dict(
        format="nullbench-batch-replay/1",
        source=marker["source"],
        profile_id=marker_id,
        role=profile["role"],
        device=profile["dut"],
        captures=records,
        prior_id=digest(prior),
        before=before,
        after=after,
        failed_additions=[q["tone"] for q in more[prior_count:] if q["verdict"] == "fail"],
        outcome="blocked"
        if before != "pass"
        else "witness"
        if after == "fail" and profile["role"] == "dut"
        else after,
        paired_confirmation=False,
        **describe(batch, plans, suite),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(required=True, dest="action")
    a = modes.add_parser("compile")
    a.add_argument("case", type=Path)
    a.add_argument("suite", type=Path)
    a.add_argument("destination", type=Path)
    b = modes.add_parser("inspect")
    b.add_argument("schedule", type=Path)
    r = modes.add_parser("read")
    r.add_argument("schedule", type=Path)
    r.add_argument("captures", type=Path, nargs="+")
    r.add_argument("--prior", type=Path)
    r.add_argument("--receipt", type=Path)
    try:
        arg = p.parse_args()
        if arg.action == "compile":
            compile_files(read(arg.case), read(arg.suite), arg.destination)
            result = describe(*check_batch(arg.destination / "fixed-batches.json"))
        elif arg.action == "inspect":
            result = describe(*check_batch(arg.schedule))
        else:
            result = aggregate(arg.schedule, arg.captures, read(arg.prior) if arg.prior else None)
            if arg.receipt:
                put_once(arg.receipt, (canonical(result) + "\n").encode())
        print(canonical(result))
        if arg.action == "read":
            return {"pass": 0, "fail": 1, "uncertain": 3}[result["after"]]
        return 0
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        ArithmeticError,
    ) as exc:
        p.exit(2, "Batch rejected. " + str(exc) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
