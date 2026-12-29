"""Bind one local width comparison to independent converter measurements.

Data-only replay. Existing sweep and corrected sine-bin widths are accepted.
All decisions are rational. No instrument connection or absolute voltage claim.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
from collections import Counter
from fractions import Fraction
from pathlib import Path

from nullbench.adc import CONTROL, HOLD, TRAIN, read_adc
from nullbench.model import canonical, digest, read, require
from tools.adc_shape import ADC, INTERIOR, SCALE, listing
from tools.hunt import save_checked

ROOT = Path("output/width")
INITIAL = (256, 1024, 2048, 3072, 3840)
LOCK = Path("bench/width-lock.json")
SINE = "independent_sine"
WIDTH = 128


def freeze():
    manifest = read(ADC / "manifest.json")
    cfg = read(LOCK)
    require(
        cfg
        == dict(
            format="nullbench-annex-width/1",
            protocol=hashlib.sha256(Path("docs/WIDTH-TRIAL.md").read_bytes()).hexdigest(),
            inputs=digest(manifest),
            sine=read("output/adc-shape.json")["sine"]["integer_sha256"],
        ),
        "different width experiment",
    )
    return cfg, manifest


def limits(center, total):
    require(
        type(center) is int and type(total) is int and 0 <= center <= total and total > 0,
        "invalid weights",
    )
    # The center is part of the denominator. It cannot vary twice.
    neighbors = total - center
    return tuple(
        Fraction(WIDTH * a * center, a * center + b * neighbors)
        for a, b in ((9, 11), (10, 10), (11, 9))
    )


def bins(x):
    require(
        len(x) in (4095, 4096) and all(type(k) is int and k >= 0 for k in x), "invalid histogram"
    )
    sums = [0]
    for w in x:
        sums.append(sums[-1] + w)

    def lookup(code):
        require(type(code) is int and code in INTERIOR, "center outside the window")
        return [x[code], sums[code + 64] - sums[code - 64]]

    return lookup


def compare(center, total):
    lo, val, hi = limits(center, total)
    return dict(
        center=center,
        total=total,
        ratio=round(float(val), 8),
        lower=round(float(lo), 8),
        upper=round(float(hi), 8),
        verdict="pass" if hi <= 4 else "fail" if lo > 4 else "uncertain",
    )


def select(discovery):
    require(set(discovery) == set(TRAIN), "selection must use just two discovery units")
    views = [bins(discovery[k]) for k in TRAIN]
    require(
        all(limits(*v(k))[-1] <= 4 for v in views for k in INITIAL), "initial discovery failure"
    )
    both = []
    for i in INTERIOR:
        if i not in INITIAL:
            gap = min(limits(*view(i))[0] for view in views)
            if gap > 4:
                both.append((gap, i))
    both.sort(key=lambda x: (-x[0], x[1]))
    return dict(
        format="nullbench-width-suite/1",
        protocol=digest(read(LOCK)),
        units=list(TRAIN),
        window=WIDTH,
        error_pct=10,
        maximum=4,
        installed=list(INITIAL),
        additional=[both[0][1]] if both else [],
        candidates=len(INTERIOR) - len(INITIAL),
        comparisons=int(bool(both)),
        qualifying=[dict(code=i, minimum_lower=str(low)) for low, i in both],
    )


def verdict(rows):
    values = {x["verdict"] for x in rows}
    return "fail" if "fail" in values else "uncertain" if "uncertain" in values else "pass"


def grade(weights, policy):
    expected = policy["installed"] + policy["additional"]
    require(set(weights) == set(map(str, expected)), "incomplete code comparison")
    rows = {str(k): compare(*weights[str(k)]) for k in expected}
    before = verdict([rows[str(k)] for k in policy["installed"]])
    after = verdict(list(rows.values()))
    return dict(before=before, after=after, decisions=rows)


def evaluate(values, policy):
    view = bins(values)
    weights = {str(k): view(k) for k in policy["installed"] + policy["additional"]}
    return grade(weights, policy)


def raw_ramp(path):
    halves = [[0] * 4096 for _ in range(2)]
    pos = 0
    with path.open(encoding="ascii", newline="") as f:
        for line in csv.reader(f):
            require(
                pos < 32768 and len(line) == 13 and int(line[0]) == pos,
                "wrong ramp dimensions or order",
            )
            for j, raw in enumerate(line[1:]):
                x = int(raw)
                require(0 <= x < 4096, "code outside 12-bit range")
                halves[j // 6][x] += 1
            pos += 1
    require(pos == 32768, "incomplete ramp")
    return halves


def reconstruct(root, raw, source, policy, manifest, hist, cfg):
    reduced = {}
    if raw is None:
        reduced = read(root / "observations.json")
    else:
        for k in TRAIN + HOLD + CONTROL:
            f = raw / (k + ".csv")
            require(
                hashlib.sha256(f.read_bytes()).hexdigest() == manifest["captures"][k]["raw_sha256"],
                "changed measurement " + k,
            )
            a, b = raw_ramp(f)
            require([x + y for x, y in zip(a, b)] == hist[k], "raw count mismatch")
            reduced[k] = [subset(x, policy) for x in (a, b)]
        data = listing(source.read_text())
        identity = hashlib.sha256(("".join(str(v) + "\n" for v in data)).encode()).hexdigest()
        require(identity == cfg["sine"], "wrong source vector")
        reduced[SINE] = subset([SCALE + x for x in data], policy)
    require(set(reduced) == set(hist) | {SINE}, "different cohort")
    return reduced


def subset(data, policy):
    v = bins(data)
    return {str(k): v(k) for k in policy["installed"] + policy["additional"]}


def replay_aggregates(root=ROOT):
    """Check decisions from six paired reductions without the original ramps."""
    cfg, _ = freeze()
    p = read(root / "suite.json")
    r = read(root / "summary.json")
    data = read(root / "observations.json")
    require(
        digest(cfg) == p["protocol"]
        and p["installed"] == list(INITIAL)
        and p["additional"] == [511]
        and p["maximum"] == 4
        and p["window"] == 128
        and p["error_pct"] == 10
        and digest(data) == r["measurements"]
        and digest(p) == r["policy"],
        "different width rule",
    )
    require(set(data) == set(TRAIN + HOLD + CONTROL) | {SINE}, "incomplete widths")
    require(grade(data[SINE], p) == r["independent"], "different sine decision")
    count = Counter()
    for name in TRAIN + HOLD + CONTROL:
        a, b = data[name]
        weights = {
            code: [x + y for x, y in zip(pair, b[code], strict=True)] for code, pair in a.items()
        }
        whole = grade(weights, p)
        role = "discovery" if name in TRAIN else "transfer" if name in HOLD else "comparison"
        count[role + "_" + whole["before"] + "_to_" + whole["after"]] += 1
        require(
            r["devices"][name] == dict(role=role, whole=whole, halves=[grade(a, p), grade(b, p)]),
            "different width measurement",
        )
    require(r["totals"] == dict(count), "changed width counts")
    return r


def run(root=ROOT, raw=None, source=None, write=False, only_selection=False):
    cfg, manifest = freeze()
    if (
        not (ADC / (TRAIN[0] + ".json.gz")).is_file()
        and not write
        and not only_selection
        and raw is None
        and source is None
    ):
        result = replay_aggregates(root)
        print(
            canonical(
                dict(
                    basis="stored window totals",
                    totals=result["totals"],
                    independent=result["independent"]["after"],
                )
            )
        )
        return result
    hist = {k: r["histogram"] for k, r in read_adc(ADC).items()}
    policy = select({k: hist[k] for k in TRAIN})
    save_checked(root / "suite.json", policy, not write)
    if only_selection:
        return policy
    require((raw is None) == (source is None), "supply both original sweeps and sine data")
    require(not write or raw is not None, "original data required for first import")
    reduced = reconstruct(root, raw, source, policy, manifest, hist, cfg)
    save_checked(root / "observations.json", reduced, not write)
    controls = Counter()
    devices = {}
    for k in TRAIN + HOLD + CONTROL:
        rows = reduced[k]
        whole = evaluate(hist[k], policy)
        require(len(rows) == 2, "missing half sweep")
        parts = [grade(w, policy) for w in rows]
        for code, item in whole["decisions"].items():
            for key in ("center", "total"):
                require(
                    sum(h["decisions"][code][key] for h in parts) == item[key],
                    "different partition",
                )
        role = "discovery" if k in TRAIN else "transfer" if k in HOLD else "comparison"
        controls[role + "_" + whole["before"] + "_to_" + whole["after"]] += 1
        devices[k] = dict(role=role, whole=whole, halves=parts)
    independent = grade(reduced[SINE], policy)
    for k, w in independent["decisions"].items():
        require(
            0 <= w["center"] <= SCALE * 21 and w["total"] <= WIDTH * SCALE * 21,
            "impossible sine width",
        )
    pairs = sum(
        (a["before"], a["after"]) == (row["whole"]["before"], row["whole"]["after"])
        for row in devices.values()
        for a in row["halves"]
    )
    stats = dict(
        format="nullbench-width-results/1",
        measurements=digest(reduced),
        policy=digest(policy),
        devices=devices,
        independent=independent,
        totals=dict(controls),
        agreeing_halves=pairs,
    )
    save_checked(root / "summary.json", stats, not write)
    print(
        canonical(
            dict(
                selected=policy["additional"],
                totals=stats["totals"],
                halves=pairs,
                independent=[independent["before"], independent["after"]],
            )
        )
    )
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--listing", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--select", action="store_true", help="select on two ramps only")
    parser.add_argument("--ramp", type=Path, help="grade a new 32768 by 13 integer CSV")
    opt = parser.parse_args()
    if opt.ramp:
        if opt.write or opt.raw or opt.listing or opt.select:
            parser.error("a new ramp is a separate read-only replay")
        replay_aggregates(opt.out)
        policy = read(opt.out / "suite.json")
        a, b = raw_ramp(opt.ramp)
        row = evaluate([x + y for x, y in zip(a, b)], policy)
        print(
            canonical(
                dict(
                    source=hashlib.sha256(opt.ramp.read_bytes()).hexdigest(),
                    whole=row,
                    halves=[evaluate(x, policy) for x in (a, b)],
                )
            )
        )
        raise SystemExit({"pass": 0, "fail": 1, "uncertain": 3}[row["after"]])
    result = run(opt.out, opt.raw, opt.listing, opt.write, opt.select)
    if opt.select:
        print(canonical(result))
