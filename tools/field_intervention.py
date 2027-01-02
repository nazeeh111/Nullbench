"""Can a short, simultaneous return check separate the two sides of a repair?"""

from __future__ import annotations

import argparse
import itertools
import re
from collections import Counter
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_source import ROOT, frozen, lock, publish, sha
from tools.field_timing import (
    BUNDLE,
    FULL,
    SIZE,
    SMALL,
    Bench,
    index,
    lane,
    load_frame,
    members,
    scans,
    tdc,
)
from tools.field_words import (
    LANES,
    WIDTH,
    classes,
    margin,
    recipe,
    screen,
    shapes,
    solve,
)

BITSTRING = [f"{i:08b}"[::-1].encode() for i in range(256)]
FIRST = (12, 0)
FOLDER = "timing"


def fingerprint():
    return frozen(
        "timing",
        [
            "tools/field_words.py",
            "tools/field_timing.py",
            "tools/field_intervention.py",
            "docs/FIELD-TIMING.md",
            "bench/field-timing.json",
        ],
    )


def limits(raw):
    """Count full runs and the two truncated edges conservatively."""
    bits = b"".join(map(BITSTRING.__getitem__, raw))
    lengths = [m.end() - m.start() for m in re.finditer(b"1+|0+", bits)]
    return min(lengths[1:-1], default=len(bits)), max(lengths)


def separate(groups, plan):
    offsets = plan["offsets"]
    return dict(
        minimum=margin(groups, offsets),
        failed=sum(margin([g], offsets) < 3 for g in groups),
        shapes=len(groups),
    )


def cycle(width, lo, hi):
    """Independent exhaustive set of finite prefixes from a run-length envelope.

    First and last runs are potentially clipped. All others are complete.
    """
    require(1 <= lo <= hi and 1 <= width <= 40 and lo >= 16, "unsupported prefix")

    def extend(prefix, next_bit):
        budget = width - len(prefix)
        if budget <= hi:
            yield prefix + [next_bit] * budget
        for n in range(lo if prefix else 1, min(hi + 1, budget)):
            yield from extend(prefix + [next_bit] * n, 1 - next_bit)

    for v in [0, 1]:
        yield from extend([], v)


def universal(offsets):
    """Exhaust all trigger phases without assuming repetition or constant duty cycle."""
    require(offsets == [0, 1, 3, 4], "different sparse return theorem")
    laws = []
    for lo, hi in [(18, 30), (19, 29), (21, 27)]:
        n = 0
        shortest = 40
        for bits in cycle(40, lo, hi):
            n += 1
            for lost in offsets:
                selected = [b for j in offsets if j != lost for b in bits[8 * j : 8 * j + 8]]
                shortest = min(shortest, sum(selected), len(selected) - sum(selected))
        laws.append(dict(short=lo, long=hi, strings=n, distance=shortest))
    # A balanced period is already enough to defeat every three-word selection.
    # Equal residues are included. Whole words are separated by multiples of 8 bits.
    rejected = 0
    for points in itertools.combinations_with_replacement(range(6), 3):
        caught = False
        for i, j in itertools.combinations(points, 2):
            if min((i - j) % 6, (j - i) % 6) <= 2:
                caught = True
        require(caught, "counterexample failed")
        rejected += 1
    return dict(envelopes=laws, three_word_classes=rejected)


def summarize(frames, proof=None, counts=None):
    """Analyze all eight simultaneous returns. The selector receives no lane identity."""
    bundles = set()
    logical = set()
    records = []
    groups = set()
    gaps = []
    present = Counter()
    changes = Counter()
    stats = Counter()
    first = None
    edges = []
    scans_seen = 0
    for c, d, blob in frames:
        hashed = sha(blob)
        require(hashed not in bundles, "repeated frame")
        bundles.add(hashed)
        lanes, actual = load_frame(blob)
        signature = sha(b"".join(lanes[k] for k in LANES))
        logical.add(signature)
        records.append([c, d, hashed, signature])
        state = classes(lanes)
        if (c, d) == FIRST:
            first = lanes
        for k, status in state.items():
            present[k, status] += 1
            changes[k] += actual[k]
            if counts is not None and k in (lane(c), lane(c) + 1):
                require(actual[k] == counts[c, d, k], "counter and raw word disagreement")
                stats["paired_checks"] += 1
            if status == "switching":
                a, b = limits(lanes[k])
                gaps.append((a, b))
                groups.update(shapes(lanes[k]))
                edges.append(actual[k])
            else:
                require(actual[k] == 0, "unexpected first edge")
        scans_seen += 1
    require(first is not None and gaps, "no simultaneous live reference")
    if proof is None:
        proof = solve(sorted(groups))
    frozen_plan = recipe(proof)
    # The booked check reads only four bytes per lane at the first setting.
    data = {j: [first[k][j] for k in LANES] for j in frozen_plan["offsets"]}
    initial = screen(data, frozen_plan)
    check = separate(groups, frozen_plan)
    evidence = dict(
        acquisition=dict(
            points=scans_seen,
            unique_packets=len(bundles),
            unique_signals=len(logical),
            summary=digest(records),
            reported=stats["paired_checks"],
        ),
        census={
            str(k): dict(
                high=present[k, "high"],
                low=present[k, "low"],
                switching=present[k, "switching"],
                rising_edges=changes[k],
            )
            for k in LANES
        },
        switching=dict(
            returns=len(gaps),
            minimum_complete_run=min(a for a, _ in gaps),
            maximum_run=max(b for _, b in gaps),
            outside_envelope=sum(a < 19 or b > 29 for a, b in gaps),
            edges=[min(edges), max(edges)],
        ),
        booked=initial,
        windows=dict(**check, starts=scans_seen * len(LANES) * (SIZE - WIDTH + 1)),
    )
    return evidence, proof, bundles, logical


def discover(blobs):
    parts = members(blobs[BUNDLE])
    check = tdc(blobs["tdc-phase.csv"], parts)
    a, proof, _, _ = summarize(scans(parts, FULL), counts=index(blobs["gate-phase.csv"]))
    return dict(
        counter=check,
        full=a,
        proof=proof,
        plan=recipe(proof),
        theorem=universal(proof["offsets"]),
        files={n: sha(b) for n, b in blobs.items()},
    )


def compare(before, after, choice):
    require(choice["files"] == {n: sha(b) for n, b in before.items()}, "changed history")
    require(sha(after[BUNDLE]) != sha(before[BUNDLE]), "same intervention")
    original = members(before[BUNDLE])
    repaired = members(after[BUNDLE])
    prior_packets = {sha(body) for _, _, body in scans(original, FULL)}
    short, _, extra, small_signals = summarize(scans(original, SMALL), choice["proof"])
    counter = tdc(after["tdc-phase.csv"], repaired)
    full, _, new, signals = summarize(
        scans(repaired, FULL), choice["proof"], index(after["gate-phase.csv"])
    )
    require(
        not (prior_packets & extra or new & (prior_packets | extra)), "reused physical recording"
    )
    return dict(
        files={n: sha(b) for n, b in after.items()},
        supplementary=short,
        repaired=full,
        counter=counter,
        prior_packets=len(prior_packets),
        shared_signals=len(small_signals & signals),
        same_plan=choice["plan"],
    )


def run(base, path, stage, check):
    stamp = lock(fingerprint(), "timing")
    dest = base / FOLDER / "discovery.json"
    if stage == "discover":
        before = Bench("before", path).load()
        data = dict(format="nullbench-timing/1", lock=stamp, **discover(before))
    else:
        choice = read(dest)
        require(
            choice["lock"] == stamp and choice["plan"] == recipe(choice["proof"]),
            "different release plan",
        )
        before = Bench("before", path).load()
        require(digest(discover(before)) == digest(choice), "changed first sweep")
        after = Bench("after", path).load()
        data = dict(
            format="nullbench-timing/1",
            lock=stamp,
            discovery=digest(choice),
            **compare(before, after, choice),
        )
        dest = base / FOLDER / "verification.json"
    publish(dest, data, check)
    print("timing", stage, digest(data), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--download", action="store_true")
    src.add_argument("--from-dir", type=Path)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    run(o.out, o.from_dir, o.stage, o.check)


if __name__ == "__main__":
    main()
