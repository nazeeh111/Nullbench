"""Replay full, sparse and timer-only capacity tests on the same accepted crossings."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_cell as study
from tools.field_source import ROOT, Archive, lock, publish, sha
from tools.field_sparse import Contract, apply, identify, plan


def assess(spec, trace, claim):
    acquired = identify(trace, study.screen(trace), spec)
    require(acquired is not None, "unreproduced event")
    event, readings = acquired
    require(
        trace.signature == claim["signal"]
        and event.time[-1] == claim["at_ms"]
        and event.terminal_uv == claim["terminal_uv"],
        "different crossing",
    )
    design = plan(spec, event, readings)
    duration = -(-(event.time[-1] * spec.ceiling * 1002) // (3600000 * 1000))
    require(
        (duration + 999) // 1000 == claim["check"]["duration_upper_mah"], "duration check failed"
    )
    return (
        event,
        readings,
        dict(sequence=trace.sequence, **design, duration_uah=duration, timer=duration < spec.limit),
    )


def audit(blob, trial, grade):
    require(sha(blob) == trial["source"] and grade["discovery"] == digest(trial), "wrong cell")
    num = int(trial["cell"][1:])
    records = {t.sequence: t for t, _, _ in study.records(blob, num)}
    results = []
    for group in grade["lanes"]:
        for block in group["blocks"]:
            if not block["adjudicated"] or block["repeat"][0] != "fail":
                continue
            spec = Contract(trial["required_mah"], group["nominal_a"])
            rows = []
            fixed = None
            for claim in block["detail"]:
                trace = records[claim["sequence"]]
                event, readings, ret = assess(spec, trace, claim)
                if fixed is None:
                    fixed = ret["selected"]
                frozen = apply(spec, event, readings, fixed)
                # Keep the anchor's actual mask. The per-run optima for repeats
                # are diagnostic lower bounds, never replacements for this mask.
                if rows:
                    ret.pop("selected")
                rows.append(dict(**ret, replay=frozen))
            results.append(
                dict(
                    first=block["first"],
                    baseline=block["baseline"],
                    ambient_c=group["ambient_c"],
                    nominal_a=group["nominal_a"],
                    trials=rows,
                )
            )
    return dict(cell=trial["cell"], required_mah=trial["required_mah"], blocks=results)


def totals(cases):
    values = Counter()
    for case in cases:
        blocks = case["blocks"]
        if not blocks:
            continue
        values["cells"] += 1
        flags = set()
        for b in blocks:
            rows = b["trials"]
            require(len(rows) == 3 and b["first"] == rows[0]["sequence"], "bad block")
            values["blocks"] += 1
            conditions = dict(
                timer=all(v["timer"] for v in rows),
                optimized=all(v["reject"] for v in rows),
                replay=all(v["replay"]["reject"] for v in rows),
                zero=all(v["replay"]["reject"] and not v["replay"]["samples"] for v in rows),
            )
            for k, v in conditions.items():
                if v:
                    values[k + "_blocks"] += 1
                    flags.add(k)
            for v in rows:
                values["discharges"] += 1
                values["optimized"] += v["reject"]
                values["timer"] += v["timer"]
                values["replay"] += v["replay"]["reject"]
                values["zero"] += v["reject"] and v["samples"] == 0
                if conditions["replay"]:
                    values["possible_readings"] += v["available"]
                    values["paid_readings"] += v["replay"]["samples"]
        for k in sorted(flags):
            values[k + "_cells"] += 1
    return dict(values)


def run(folder, path, check=False):
    source = Archive("nasa", path)
    d = read(ROOT / "cell/discovery.json")
    v = read(ROOT / "cell/verification.json")
    require(
        d["lock"] == lock(study.fingerprint(), "cell") and v["discovery"] == digest(d),
        "changed input",
    )
    cases = []
    for c, g in zip(d["records"], v["records"], strict=True):
        cases.append(audit(source.get(c["cell"] + ".mat"), c, g))
    result = dict(
        format="nullbench-field-prune/1", evidence=digest(v), cases=cases, summary=totals(cases)
    )
    publish(folder / "cell/prune.json", result, check)
    print(digest(result), result["summary"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    opts = p.parse_args()
    run(opts.root, opts.from_dir, opts.check)


if __name__ == "__main__":
    main()
