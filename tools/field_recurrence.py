"""Independently check the extra-byte decision and break its recurrence assumption.

This is a post-hoc sensitivity and a consistency audit, not another trial.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_rotation as experiment
from tools.field_source import ROOT, lock, publish, sha
from tools.field_timing import BUNDLE, FULL, Bench, load_frame, members, scans


def arc(d):
    return min(d % 48, (-d) % 48)


def encode(start, width):
    """Independent representation of a single pulse as six time-ordered bytes."""
    return bytes(
        sum(int((j * 8 + k - start) % 48 < width) << k for k in range(8)) for j in range(6)
    )


MODEL = {(s, w): encode(s, w) for s in range(48) for w in range(19, 30)}


def mismatch(a, b):
    return sum((x ^ y).bit_count() for x, y in zip(a, b, strict=True))


def exact(raw):
    candidates = {}
    for (start, width), stream in MODEL.items():
        err = mismatch(raw[:6], stream)
        if err <= 1:
            candidates[start, width] = err
    require(candidates, "unmodeled reference")
    return candidates


def check_witness(piece, streams, g):
    i = piece["lane"]
    for setting, name in enumerate(("first", "second")):
        s, w, c = piece[name]
        require(
            c == mismatch(streams[setting][i][:6], MODEL[s, w]) <= 1, "incorrect observed error"
        )
    require(
        piece["movement"] == arc(piece["second"][0] - piece["first"][0] - g),
        "wrong relative movement",
    )


def shifted(raw, model, jitter):
    """Both edges can move independently by at most jitter relative to the initial pulse."""
    s, w = model
    return any(
        arc(r - s) <= jitter and arc(r + l - s - w) <= jitter and pulse == raw
        for (r, l), pulse in MODEL.items()
    )


def alternative(example, streams):
    g = example["origin"]
    for piece in [*example["references"], example["target"]]:
        check_witness(piece, streams, g)
    controls = example["references"]
    require(
        sorted(r["lane"] for r in controls) == list(range(8, 14))
        and sum(v["movement"] <= 1 for v in controls) >= 5,
        "unverified controls",
    )
    # A later period matching the observation exactly is an admissible continuation,
    # even if the error allowance for the first period has been used up.
    target = example["target"]
    require(target["lane"] == 15, "wrong boundary")
    budget = 0
    periods = []
    for q, name in enumerate(("first", "second")):
        trace = streams[q][15]
        blocks = [trace[i : i + 6] for i in range(0, len(trace) - 5, 6)]
        require(len(blocks) == 682 and len(set(blocks)) == 1, "unqualified recurrence")
        s, w, err = target[name]
        support = next(j for j in range(3) if shifted(blocks[1], (s, w), j))
        budget = max(budget, support)
        periods.append(len(blocks))
        require(blocks[-1].startswith(trace[6 * len(blocks) :]), "unexpected tail")
    return dict(origin=g, motion=target["movement"], required_jitter=budget, full_periods=periods)


def bounds(shifts, first, second):
    return [
        op(arc(s - t - g) for t, w in first for s, u in second for g in shifts) for op in (min, max)
    ]


def verify(streams, witness, queries):
    """Reconstruct nuisance choices from the numerical data with a different solver."""
    pools = [{k: exact(bits) for k, bits in lanes.items()} for lanes in streams]
    common = []
    for g in range(-24, 24):
        votes = sum(bounds([g], pools[0][k], pools[1][k])[0] <= 1 for k in range(8, 14))
        if votes >= 5:
            common.append(g)
    require(len(common) > 0, "no clock match")
    pending = [p[15] for p in pools]
    before = bounds(common, *pending)
    require(queries == [dict(lane=15, setting=0, offset=6, erased=False)], "different request")
    new = {
        k: e
        for k, e in pending[0].items()
        if (MODEL[k][0] ^ streams[0][15][6]).bit_count() + e <= 1
    }
    require(new, "incompatible extension")
    after = bounds(common, new, pending[1])
    # With nonzero jitter the two specific first-period alternatives have
    # compatible continuations, regardless of how many more lane-15 words we read.
    examples = [alternative(case, streams) for case in witness]
    # A separate bound on the trigger offset can settle the same question.
    clock = [
        dict(samples=j, interval=bounds([x for x in common if abs(x) <= j], *pending))
        for j in range(4)
    ]
    return dict(
        compatible_origins=common,
        first=before,
        extended=after,
        alternative=examples,
        independent_origin=clock,
        possible_rises=sorted({s for s, w in new}),
    )


def stress(base, path, check):
    first = read(base / "contrast/discovery.json")["cases"]["repaired"]["6"]
    after = read(base / "contrast/extension.json")
    require(after["lock"] == lock(experiment.fingerprint(), "next"), "changed pulse plan")
    packet = members(Bench("after", path).get(BUNDLE))
    parts = [b for c, d, b in scans(packet, FULL) if c == 6 and d in (0, 65535)]
    require(list(map(sha, parts)) == first["source"], "different endpoints")
    lanes = [load_frame(raw)[0] for raw in parts]
    follow = after["channels"]["6"]["first"]["follow"]
    review = verify(lanes, first["competing"][0], follow["queries"])
    n = 0
    for shift in range(48):
        record = experiment.trial(lanes, 6, shift)
        require(
            record["action"] == "hold"
            and record["extra"] == 1
            and record["follow"]["status"] == "resolved",
            "shift-dependent recovery",
        )
        q = record["follow"]["queries"][0]
        require(q["lane"] == 15, "different target")
        n += 1
    # Check all possible delivered values of the single additional observation,
    # including a known loss. Counts are possibilities, not probabilities.
    table = Counter()
    pools = [exact(v[15]) for v in lanes]
    for v in [None, *range(256)]:
        rest = {
            p: e for p, e in pools[0].items() if v is None or e + (MODEL[p][0] ^ v).bit_count() <= 1
        }
        if rest:
            lo, hi = bounds(review["compatible_origins"], rest, pools[1])
            table["moves" if lo > 5 else "within" if hi <= 5 else "ambiguous"] += 1
        else:
            table["unsupported"] += 1
    result = dict(
        format="nullbench-recurrence/1",
        parent=digest(after),
        shift_checks=n,
        target=review,
        branches=dict(table),
    )
    publish(base / "contrast/sensitivity.json", result, check)
    print(result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--download", action="store_true")
    src.add_argument("--from-dir", type=Path)
    p.add_argument("--check", action="store_true")
    opt = p.parse_args()
    stress(ROOT, opt.from_dir, opt.check)
