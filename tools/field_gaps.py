"""Retain interrupted Paderborn slots as zero votes, without filling any gap."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_clock as clock
from tools.field_bearing import KAT_BANDS, ORDER_KEYS, REPEAT, TESTS, names
from tools.field_lines import check_tone
from tools.field_mat import parse
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha

INTERRUPTED = {"N15_M01_F10_KI01_1.mat", "N15_M07_F04_KI04_9.mat"}


def fingerprint():
    return frozen(
        "gaps",
        [
            "tools/field_gaps.py",
            "docs/FIELD-GAPS.md",
            "bench/field-clock-lock.json",
            "output/field/pader/discovery.json",
        ],
    )


def carrier(proposal, unit, family):
    previous = [r["lines"][family] for r in proposal[unit]["readings"]]
    return max(
        range(len(KAT_BANDS)),
        key=lambda b: sum(v["score_mdb"] for v in previous if v["carrier"] == b),
    )


def observe(raw, name, unit, run, proposal):
    import numpy as np

    row = dict(file=sha(raw), run=run)
    try:
        trace = clock.motor(raw, name)
    except ValueError as exc:
        if name not in INTERRUPTED or str(exc) != "invalid, short or interrupted sample clock":
            raise
        rows = parse(raw, name[:-4])
        t = next(x for x in rows["X"].data if x["Raster"].data == "HostService")["Data"].vector()
        gaps = np.diff(t)
        require(gaps.min() > 0 and gaps.max() >= 0.001, "wrong interruption")
        return dict(
            **row,
            invalid="clock",
            gaps=int((gaps >= 0.001).sum()),
            max_gap_ns=round(float(gaps.max()) * 1e9),
        )
    require(name not in INTERRUPTED, "absent clock gap")
    x = trace["signal"]
    rps = trace["rps"]
    checks = {}
    for k in ORDER_KEYS:
        pred = proposal[unit]["predicted"][k]
        if pred["declared"]:
            hz = rps * pred["order_ppm"] / 1e6
            b = carrier(proposal, unit, k)
            checks[k] = dict(
                carrier=b,
                frequency_millihz=round(hz * 1000),
                **check_tone(x, 64000, hz, KAT_BANDS[b]),
            )
    return dict(
        **row, raw_samples=trace["count"], **clock.grades(x, 64000, rps, True), check=checks
    )


def compare(proposal, measured):
    # Only the vote adapter sees these two placeholders. Zero score never joins
    # the set of strong observations that can decide order or transfer.
    missing = dict(
        lines={k: dict(score_mdb=0, order_ppm=0) for k in ORDER_KEYS},
        check={k: dict(above_6db=0) for k in ORDER_KEYS},
    )
    votes = {}
    for unit, states in measured.items():
        require(set(states) == set(TESTS), "missing condition")
        votes[unit] = {}
        for key, group in states.items():
            require(tuple(x["run"] for x in group) == REPEAT, "missing slot")
            require(key != TESTS[0] or not any("invalid" in x for x in group), "incomplete primary")
            votes[unit][key] = [missing if "invalid" in x else x for x in group]
    table = clock.compare(proposal, votes)
    for unit, entry in table.items():
        entry["measured"] = measured[unit]
        for family, pred in proposal[unit]["predicted"].items():
            group = measured[unit][TESTS[0]]
            v = clock.consensus(group, family, clock.RECHECK)
            match = (
                pred["declared"]
                and v["declared"]
                and abs(v["order_ppm"] - pred["order_ppm"]) <= clock.BAND
            )
            valid = match and sum(x["check"][family]["above_6db"] >= 2 for x in group) >= 3
            result = entry["comparisons"][family]
            require(
                (match, valid) == (result["speed_transfer"], result["independent_speed"]),
                "primary changed",
            )
    return table


def run(folder, source, check=False):
    tag = lock(fingerprint(), "gaps")
    search = read(folder / "pader" / "discovery.json")
    require(
        search == read(ROOT / "pader" / "discovery.json") and search["lock"] == clock.version(),
        "changed predictions",
    )
    proposal = search["prediction"]
    a = Archive("pader", source)
    units = names(a)
    records = {u: {key: [] for key in TESTS} for u in units}
    seen = {r["file"] for entry in proposal.values() for r in entry["readings"]}
    for condition in TESTS:
        jobs = [(u, i) for u in units for i in REPEAT]
        targets = [f"{condition}_{u}_{i}.mat" for u, i in jobs]
        for (unit, run), (name, raw) in zip(jobs, a.stream(targets), strict=True):
            require(
                name == f"{condition}_{unit}_{run}.mat" and sha(raw) not in seen,
                "reused or misplaced recording",
            )
            row = observe(raw, name, unit, run, proposal)
            records[unit][condition].append(row)
            seen.add(row["file"])
    record = dict(
        format="nullbench-spin-check/3",
        task="pader",
        lock=tag,
        discovery=digest(search),
        result=compare(proposal, records),
    )
    publish(folder / "pader" / "verification.json", record, check)
    print("verify", digest(record), flush=True)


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
