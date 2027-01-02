"""Identify simultaneous phase jumps in a repaired gate and its live controls.

All calculations use recorded bits. Phase counts are relative to the start
of each buffer, with no claim of absolute time calibration.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_source import ROOT, frozen, lock, publish, sha
from tools.field_timing import (
    BUNDLE,
    FULL,
    SIZE,
    Bench,
    lane,
    load_frame,
    members,
    scans,
)
from tools.field_words import LANES

UNIT = 1000
PERIOD = 48
WIDTH = 8 * SIZE
CLIP = (1 << WIDTH) - 2
STRIPE = sum(1 << j for j in range(0, WIDTH, PERIOD))
STEPS = (0, 655, 1311, 1966, 1311, 655, 0)


def fingerprint():
    return frozen(
        "phase",
        [
            "tools/field_phase.py",
            "docs/FIELD-PHASE.md",
            "bench/field-timing-lock.json",
            "tools/field_timing.py",
            "tools/field_words.py",
            "bench/field-timing.json",
        ],
    )


def wrap(x, n=UNIT * PERIOD):
    return (x + n // 2) % n - n // 2


def phase(bits):
    # Population average after unfolding the occupied bins about the modal bin.
    counts = [(bits & (STRIPE << j)).bit_count() for j in range(PERIOD)]
    center = counts.index(max(counts))
    total = sum(counts)
    require(650 <= total <= 710, "unexpected number of edges")
    base = [(wrap(j - center, PERIOD), c) for j, c in enumerate(counts) if c]
    # A phase in a seriously split or scattered capture is not identifiable here.
    if max(j for j, _ in base) - min(j for j, _ in base) > 4:
        return None
    numer = sum(j * c for j, c in base)
    mean = (2 * UNIT * numer + total) // (2 * total)
    return (UNIT * center + mean) % (UNIT * PERIOD)


def edges(raw):
    require(len(raw) == SIZE, "incomplete word stream")
    x = int.from_bytes(raw, "little")
    transitions = (x ^ (x << 1)) & CLIP
    return phase(transitions & x), phase(transitions & ~x)


def describe(blob):
    words, _ = load_frame(blob)
    return {k: edges(v) for k, v in words.items()}


def compare(a, b, c):
    target = [lane(c), lane(c) + 1]
    if any(q is None for table in [a, b] for row in table.values() for q in row):
        return dict(status="dispersed")
    movement = [[wrap(y - x) for x, y in zip(a[k], b[k], strict=True)] for k in target]
    controls = [
        max(abs(wrap(y - x)) for x, y in zip(a[k], b[k], strict=True))
        for k in LANES
        if k not in target
    ]
    shifts = [x for r in movement for x in r]
    small = sum(q <= 2000 for q in controls)
    coherent = (min(shifts) >= 8000 or max(shifts) <= -8000) and max(shifts) - min(shifts) <= 3000
    return dict(
        changes=movement,
        controls=controls,
        steady=small,
        status=("local" if small >= 5 else "shared") if coherent else "no-step",
    )


def first(files):
    prior = {}
    shifts = []
    sources = []
    for c, d, blob in scans(files, FULL):
        sources.append(sha(blob))
        data = describe(blob)
        if c in prior:
            prev, q = prior[c]
            r = compare(q, data, c)
            shifts.append(dict(channel=c, start=prev, stop=d, **r))
        prior[c] = (d, data)
    require(len(sources) == len(set(sources)) == 404 and len(shifts) == 400, "missing comparison")
    focus = next(x for x in shifts if (x["channel"], x["start"], x["stop"]) == (8, 655, 1311))
    highlights = [x for x in shifts if x["status"] != "no-step"]
    return dict(
        count=len(shifts),
        source=digest(sources),
        observations=digest(shifts),
        focus=focus,
        highlights=highlights,
    )


def repeat(files):
    seen = {sha(blob) for _, _, blob in scans(files, FULL)}
    original = len(seen)
    visits = []
    for run in range(3):
        past = None
        for i, code in enumerate(STEPS):
            raw = files[f"phase8-check/r{run}-i{i}-code{code}.json.gz"]
            require(sha(raw) not in seen, "repeated packet")
            seen.add(sha(raw))
            now = describe(raw)
            if i:
                lo, hi = sorted([STEPS[i - 1], code])
                delta = compare(past, now, 8) if code == hi else compare(now, past, 8)
                visits.append(
                    dict(
                        run=run,
                        direction="up" if code == hi else "down",
                        start=lo,
                        stop=hi,
                        **delta,
                    )
                )
            past = now
    focus = [x for x in visits if x["start"] == 655 and x["stop"] == 1311]
    require(len(focus) == 6 and len(visits) == 18, "missing interval")
    return dict(
        captures=len(seen) - original,
        readings=visits,
        supported=sum(x["status"] == "local" for x in focus),
        shared=sum(x["status"] == "shared" for x in focus),
        unresolved=sum(x["status"] == "dispersed" for x in focus),
    )


def run(base, path, stage, check):
    tag = lock(fingerprint(), "phase")
    raw = Bench("after", path).get(BUNDLE)
    files = members(raw)
    folder = base / "phase"
    dest = folder / "discovery.json"
    result = dict(format="nullbench-phase/1", lock=tag, source=sha(raw))
    if stage == "discover":
        result.update(table=first(files))
    else:
        parent = read(dest)
        require(parent["lock"] == tag and parent["source"] == sha(raw), "different phase study")
        result.update(discovery=digest(parent), table=repeat(files))
        dest = folder / "verification.json"
    publish(dest, result, check)
    print(stage, digest(result), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--download", action="store_true")
    src.add_argument("--from-dir", type=Path)
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    run(ROOT, o.from_dir, o.stage, o.check)


if __name__ == "__main__":
    main()
