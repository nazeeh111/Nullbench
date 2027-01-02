"""Compare the two most widely separated gate commands across configuration and repair."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_motion as motion
from tools.field_source import ROOT, frozen, lock, publish, sha
from tools.field_timing import (
    BUNDLE,
    FULL,
    SMALL,
    Bench,
    lane,
    load_frame,
    members,
    scans,
)

ADDITIONAL = (
    "gate12-original20/ch12-000-00000.json.gz",
    "gate12-original20/ch12-019-65535.json.gz",
)


def fingerprint():
    return frozen(
        "contrast",
        [
            "docs/FIELD-CONTRAST.md",
            "tools/field_motion.py",
            "tools/field_contrast.py",
            "tools/field_gate.py",
            "tools/field_timing.py",
            "tools/field_words.py",
            "bench/field-timing.json",
        ],
    )


def trial(pair, key):
    inputs = {}
    require(len(pair) == 2 and pair[0] != pair[1], "duplicate or missing frame")
    for q, raw in enumerate(pair):
        lanes, _ = load_frame(raw)
        for j in range(6):
            inputs[q, j] = [v[j] for v in lanes.values()]
    verdict = motion.analyze(inputs, lane(key), True)
    # Check both addressed returns against the simultaneous controls.
    held = motion.partial(inputs, motion.ORDER, (lane(key), lane(key) + 1))
    require(held == verdict["full"], "unstable replay")
    return dict(
        source=[sha(v) for v in pair],
        report=verdict,
        static=[
            k
            for k in lanes
            if all(all(inputs[q, j][k - 8] == 255 for j in range(6)) for q in range(2))
        ],
        competing=motion.witness(inputs, verdict),
    )


def primary(before, after):
    cases = {}
    for label, n, source in [
        ("suppressed", SMALL, before),
        ("original", FULL, before),
        ("repaired", FULL, after),
    ]:
        packets = {}
        for c, d, b in scans(source, n):
            if d in (0, 65535):
                packets[c, d] = b
        cases[label] = {
            str(c): trial([packets[c, 0], packets[c, 65535]], c) for c in (12, 10, 8, 6)
        }
    return cases


def run(base, path, stage, check):
    stamp = lock(fingerprint(), "contrast")
    folder = base / "contrast"
    first = folder / "discovery.json"
    before = members(Bench("before", path).get(BUNDLE))
    if stage == "discover":
        cases = primary(before, members(Bench("after", path).get(BUNDLE)))
        data = dict(format="nullbench-contrast/1", lock=stamp, plan=motion.plan(), cases=cases)
        dest = first
    else:
        parent = read(first)
        require(parent["lock"] == stamp and parent["plan"] == motion.plan(), "different comparison")
        ids = {
            sig
            for section in parent["cases"].values()
            for t in section.values()
            for sig in t["source"]
        }
        require(len(ids) == 24, "missing or repeated packet")
        control = trial([before[k] for k in ADDITIONAL], 12)
        require(ids.isdisjoint(control["source"]), "duplicate gate recording")
        data = dict(
            format="nullbench-contrast/1", lock=stamp, discovery=digest(parent), control=control
        )
        dest = folder / "verification.json"
    publish(dest, data, check)
    print(stage, digest(data), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--download", action="store_true")
    src.add_argument("--from-dir", type=Path)
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    run(ROOT, o.from_dir, o.stage, o.check)
