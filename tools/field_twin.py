"""Exact exposure search with independently shifted triggers and a perpendicular check."""

from __future__ import annotations

import argparse
import io
from itertools import combinations
from math import isqrt
from pathlib import Path
from statistics import median

from nullbench.model import digest, read, require
from tools import field_transfer
from tools.field_source import ROOT, frozen, lock, publish, sha
from tools.field_transfer import Additional

FULL = 20480
LENGTHS = (320, 640, 1280, 2560, 5120, 10240, FULL)
SCHEDULE = tuple(range(1, 2156, 12))
WARM = 21
ONE = 1000000


def fingerprint():
    return frozen(
        "twin",
        [
            "bench/field-transfer-lock.json",
            "tools/field_twin.py",
            "docs/FIELD-TWIN.md",
            "output/field/transfer/discovery.json",
            "output/field/transfer/verification.json",
        ],
    )


def version():
    field_transfer.version()
    return lock(fingerprint(), "twin")


def capture(raw):
    import numpy as np

    x = np.loadtxt(io.BytesIO(raw), comments=None)
    require(
        x.shape == (FULL, 8) and np.isfinite(x).all() and np.max(abs(x)) <= 32,
        "invalid sensor frame",
    )
    y = np.rint(1000 * x)
    require(np.max(abs(y - 1000 * x)) < 1e-6, "different resolution")
    y = y.astype(np.int64).T
    return y[::2], y[1::2]


def variance(values):
    n = len(values)
    return n * sum(v * v for v in values) - sum(values) ** 2


def factor(q, n, b, high):
    require(type(b) is int and b > 0 and 0 < n <= FULL and q >= 0, "invalid variance")
    top = 103 if high else 97
    bottom = 97 if high else 103
    num = q * (FULL * ONE * top) ** 2
    den = b * (n * bottom) ** 2
    v = isqrt(num // den)
    return v + int(high and den * v * v != num)


def ranges(channels, n):
    """Bounded by FULL**2 * 32000**2, within signed 64-bit arithmetic."""
    import numpy as np

    x = np.asarray(channels, dtype=np.int64)
    require(
        x.ndim == 2
        and x.shape[0] == 4
        and 1 <= n <= x.shape[1] <= FULL
        and x.min() >= -32000
        and x.max() <= 32000,
        "bad window",
    )

    def sweep(y):
        sums = np.zeros((len(y), y.shape[1] + 1), dtype=np.int64)
        np.cumsum(y, axis=1, out=sums[:, 1:])
        return sums[:, n:] - sums[:, :-n]

    q = n * sweep(x * x) - sweep(x) ** 2
    return [(int(np.min(r)), int(np.max(r))) for r in q]


def bounds(spans, n, cal):
    return [
        [factor(lo, n, b, False), factor(hi, n, b, True)]
        for (lo, hi), b in zip(spans, cal, strict=True)
    ]


def margin(row, target, controls):
    require(
        len(row) == 4
        and 1 <= target <= 4
        and len(controls) == 2
        and len(set(controls)) == 2
        and all(1 <= i <= 4 and i != target for i in controls),
        "invalid sensor assignment",
    )
    low = row[target - 1][0]
    return min(4 * (low - 1500000), *(4 * low - 5 * row[j - 1][1] for j in controls))


def choices(rows, target):
    # Four times the clearance, in ppm, preserves exact strict boundaries.
    return [
        dict(controls=list(c), clearance=min(margin(r, target, c) for r in rows))
        for c in combinations([k for k in range(1, 5) if k != target], 2)
    ]


def design(history, target, base):
    trials = []
    for n in LENGTHS:
        rows = [bounds(ranges(x, n), n, base) for x in history]
        offers = choices(rows, target)
        trials.append(dict(samples=n, bounds=rows, offers=offers))
        win = next((p for p in offers if p["clearance"] > 0), None)
        if win:
            return dict(position=target, samples=n, controls=win["controls"], menu=trials)
    raise ValueError("no witness on a qualifying history")


def following(index):
    return [i for i in range(index + 1, index + 4) if i < 2156]


def targets(stage, folder):
    if stage == "discover":
        return list(SCHEDULE)
    require(stage == "verify", "bad stage")
    items = read(folder / "twin/discovery.json")["decisions"]["proposals"]
    return sorted({i for p in items for i in following(p["anchor"])})


def streams(a, indices):
    keys = a.names["first"]
    for i, (name, blob) in zip(indices, a.stream([keys[i] for i in indices]), strict=True):
        require(name == keys[i] and i % 6 != 0, "reused or reordered stream")
        yield i, sha(blob), capture(blob)


def discover(a):
    warm = []
    records = []
    history = []
    proposals = []
    closed = set()
    seen = set()
    baseline = None
    for i, token, (x, y) in streams(a, SCHEDULE):
        require(token not in seen, "duplicate recording")
        seen.add(token)
        obs = dict(index=i, file=token)
        records.append(obs)
        if baseline is None:
            warm.append([[z[0] for z in ranges(axis, FULL)] for axis in (x, y)])
            if len(warm) == WARM:
                baseline = [
                    [median(row[k][lane] for row in warm) for lane in range(4)] for k in range(2)
                ]
            continue
        obs["bounds"] = bounds(ranges(x, FULL), FULL, baseline[0])
        history = (history + [x])[-3:]
        if len(history) < 3:
            continue
        rows = [r["bounds"] for r in records[-3:]]
        for pos in range(1, 5):
            if pos not in closed and any(p["clearance"] > 0 for p in choices(rows, pos)):
                offer = design(history, pos, baseline[0])
                proposals.append(dict(anchor=i, **offer))
                closed.add(pos)
    return dict(calibration=baseline, records=records, proposals=proposals)


def confirm(a, proposals, todo):
    used = {r["file"] for r in proposals["records"]}
    frames = {}
    for j, token, both in streams(a, todo):
        require(j not in SCHEDULE and token not in used, "reused check")
        used.add(token)
        frames[j] = (token, both)
    results = []
    for p in proposals["proposals"]:
        attempts = []
        for j in following(p["anchor"]):
            token, waves = frames[j]
            rows = []
            n = p["samples"]
            for k, axis in enumerate(waves):
                # Independent direct summation on each prefix, no rolling sums.
                q = [variance(line[:n].tolist()) for line in axis]
                rows.append(bounds([(v, v) for v in q], n, proposals["calibration"][k]))
            scores = [margin(r, p["position"], p["controls"]) for r in rows]
            attempts.append(
                dict(index=j, file=token, bounds=rows, clearance=scores, agrees=min(scores) > 0)
            )
        results.append(
            dict(
                position=p["position"],
                trials=attempts,
                confirmed=len(attempts) == 3 and sum(t["agrees"] for t in attempts) >= 2,
            )
        )
    return results


def run(folder, path, stage, check):
    seal = version()
    a = Additional(path)
    target = folder / "twin" / "discovery.json"
    if stage == "discover":
        record = dict(format="nullbench-field-twin/1", lock=seal, decisions=discover(a))
    else:
        d = read(target)
        require(d["lock"] == seal, "wrong exposure model")
        data = confirm(a, d["decisions"], targets(stage, folder))
        record = dict(
            format="nullbench-field-twin-check/1", lock=seal, discovery=digest(d), checks=data
        )
        target = folder / "twin" / "verification.json"
    publish(target, record, check)
    print(stage, digest(record), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    run(args.root, args.from_dir, args.stage, args.check)


if __name__ == "__main__":
    main()
