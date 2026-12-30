"""Retrospective frequency transfer on the archived long voltage/current measurements.

Only the four installed readings and the requested prefixes reach the policy.
Search and selection run before either full grid is scored. No raw arrays are saved.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path

from nullbench.model import digest, read, require
from nullbench.storage import put_once
from tools.driver_data import Meter, source
from tools.driver_policy import grade, screen, settings
from tools.long_trial import NAMES, Pooled, arrays, lock, power, winner
from tools.resonance import gaps, rational
from tools.resonance_trial import cost

ROOT = Path("output/loadline")
OLD = Path("output/trace/long")
POLICIES = ("rational", "adaptive", "gaps", "track", "wide", "dual")
MEASURES = ("primary", "repeat", "pooled")


def predict(old, known, scale):
    """Predict response, using weak readings as hints only. Grades require coherence."""
    import numpy as np

    menu = np.arange(old[0], old[-1] + 1)
    good = sorted(h for h in known if known[h][2] >= 0.8)
    if len(good) < 4:
        return menu, None
    samples = np.array(good, dtype=float)
    z = np.array([complex(*known[h][:2]) / scale for h in good])
    fit = []
    for estimate, rms in rational(samples, z, menu):
        positive = estimate.real > 0
        if positive.mean() < 0.96:
            continue
        response = np.where(positive, np.minimum(abs(estimate), 7), 0)
        fit.append((1 / (0.045 + rms), response))
    if not fit:
        return menu, None
    values = np.stack([v for _, v in fit])
    weights = [p for p, _ in fit]
    return menu, np.average(values, axis=0, weights=weights) + 0.18 * values.std(axis=0)


def choose(old, known, scale):
    """Follow a fitted peak with progressively finer local sampling on both flanks."""
    import numpy as np

    menu, y = predict(old, known, scale)
    if y is None:
        return gaps(old[0], old[-1], known)
    n = len(known) - len(old)
    # Downweight duplicates, without forcing the last probes to leave a steep peak.
    locations = np.asarray(list(known))
    distance = np.min(abs(np.log(menu[:, None] / locations)), axis=1)
    width = 0.033 if n < 3 else 0.012
    bonus = np.minimum(1, distance / 0.28)
    score = (y**3) * (1 - 0.88 * np.exp(-distance / width)) + 0.06 * bonus
    return max((round(float(s), 7), int(h)) for h, s in zip(menu, score) if int(h) not in known)[1]


def select(known, scale):
    """Return a single peak and a pair spanning drift, chosen only from usable observations."""
    good = sorted(h for h, v in known.items() if v[2] >= 0.95)
    if not good:
        return []
    # Predict a slightly displaced resonance. Integrate over 17 log shifts,
    # accounting for poor coherence. No unseen measured values are interpolated.
    best = max(power(known[h]) for h in good)

    def quality(h):
        relative = math.sqrt(power(known[h]) / best)
        return relative**3 * (0.8 + 0.2 * (known[h][2] - 0.95) / 0.05)

    def score(pair):
        # A narrow response can shift. Reward covering expected positions
        # near *each* measured local maximum.
        value = 0
        for g in good:
            for k in range(-8, 9):
                err = min(abs(math.log(h / g) - 0.005 * k) for h in pair)
                value += quality(g) ** 4 * math.exp(-0.5 * (err / 0.022) ** 2)
        return round(value / 17 * min(quality(h) for h in pair) ** 0.35, 7), pair

    one = winner(known)
    duo = max((score(pair) for pair in itertools.combinations(good, 2)), default=(0, (one,)))[1]
    return [one, list(duo)]


def observe(seed, old, scale, policy, earlier):
    seen = {}
    hints = {}

    def buy(h):
        require(h not in seen and old[0] <= h <= old[-1], "invalid purchase")
        seen[h] = seed(h, policy == "wide")
        hints[h] = seed(h, True) if policy == "dual" else seen[h]

    for h in old:
        buy(h)
    choices = [select(seen, scale)]
    path = []
    for i in range(8):
        h = earlier["paths"][policy][i] if policy in earlier["paths"] else choose(old, hints, scale)
        require(type(h) is int and old[0] < h < old[-1], "illegal choice")
        buy(h)
        choices.append(select(seen, scale))
        path.append(h)
    return dict(
        path=path, choices=choices, cost_us=sum(map(cost, path)), observed=seen, hints=digest(hints)
    )


def score(values, peak, chosen):
    """Score a preselected set. A missing or incoherent measurement earns no credit."""
    ratios = [
        math.sqrt(power(values[h]) / power(peak)) if values[h][2] >= 0.95 else 0 for h in chosen
    ]
    # Truncate here. Never give an estimate just below 95% credit by rounding.
    return math.floor(max(ratios, default=0) * 1_000_000)


def run_group(name, group, records, verify_sums=True):
    prior = read(OLD / name / "search.json")["groups"][group]
    archived = read(OLD / name / "audit.json")["records"][group]
    scale = prior["scale"]
    old = prior["old"]
    a, b = (records[group, i] for i in (0, 1))
    require(old == settings(a["low"], a["high"]), "different settings")
    m = Meter(a)
    pooled = Pooled(a)
    observed = {}

    def sensor(h, wide):
        key = h, wide
        if key not in observed:
            observed[key] = pooled.measure(h) if wide else m.measure(h)
        return observed[key]

    paths = {p: observe(sensor, old, scale, p, prior) for p in POLICIES}
    for h, row in prior["primary"].items():
        require(sensor(int(h), False) == row, "different primary spectrum")
    grids = {}
    peaks = {}
    for key, meter in zip(MEASURES, (m, Meter(b), Pooled(b))):
        grid = {h: meter.measure(h) for h in range(old[0], old[-1] + 1)}
        h = winner(grid)
        require(
            archived[key]["peak_hz"] == h and archived[key]["peak"] == grid[h], "different peak"
        )
        grids[key] = grid
        peaks[key] = grid[h]
        if verify_sums and isinstance(meter, Meter):
            for p in {
                *old,
                h,
                *(k for name in ("track", "wide", "dual") for k in paths[name]["path"]),
            }:
                require(meter.measure(p, True) == grid[p], "different direct sum")
    result = {}
    for policy, walk in paths.items():
        ratios = {}
        for key in MEASURES:
            x = grids[key]
            ratios[key] = [
                ([score(x, peaks[key], [c[0]]), score(x, peaks[key], c[1])] if c else [0, 0])
                for c in walk["choices"]
            ]
        eligible = screen([grids["primary"][h] for h in old], scale) == "pass"
        first = next((h for h in walk["path"] if grade(grids["primary"][h], scale) == "fail"), None)
        confirmed = bool(
            eligible
            and first
            and screen([grids["repeat"][h] for h in old], scale) == "pass"
            and grade(grids["repeat"][first], scale) == "fail"
        )
        obs = walk.pop("observed")
        result[policy] = dict(
            **walk, observations=digest(obs), confirmed=confirmed, ratios_ppm=ratios
        )
    return dict(name=name, group=group, installed=old, policies=result)


def summarize(rows):
    out = {}
    for p in POLICIES:
        r = [d["policies"][p] for d in rows]
        stats = dict(
            purchases=sum(len(v["path"]) for v in r),
            cost_us=sum(v["cost_us"] for v in r),
            confirmed=sum(v["confirmed"] for v in r),
            one_repeat_us=sum(cost(v["choices"][-1][0]) for v in r if v["choices"][-1]),
            two_repeat_us=sum(cost(h) for v in r if v["choices"][-1] for h in v["choices"][-1][1]),
        )
        for key in MEASURES:
            stats[key] = {}
            for i, method in enumerate(("one", "two")):
                counts = [sum(v["ratios_ppm"][key][j][i] >= 950000 for v in r) for j in range(9)]
                stats[key][method] = counts
                if i == 0 and p in POLICIES[:3]:
                    require(
                        counts == read(OLD / "summary.json")["near_peak"][p][key],
                        "changed baseline scores",
                    )
        out[p] = stats
    return out


def trial(archive=None, verify=True):
    rows = []
    for name in NAMES:
        local = Path(archive) if archive else None
        if local and (local / (name + ".asdf")).is_file():
            local = local / (name + ".asdf")
        body = source(name, local, local is None)
        require(
            hashlib.sha256(body).hexdigest() == read(OLD / name / "search.json")["member"],
            "different member",
        )
        data = arrays(body)
        rows.extend(run_group(name, g, data, verify) for g, k in sorted(data) if not k)
        print("scored", name, flush=True)
        del data, body
    return dict(
        format="nullbench-load-transfer/1",
        long=lock(),
        totals=summarize(rows),
        records=rows,
        direct_checks=verify,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--archive", type=Path)
    group.add_argument("--download", action="store_true")
    p.add_argument("--write", type=Path)
    args = p.parse_args()
    result = trial(args.archive)
    if args.write:
        put_once(args.write, (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    else:
        require(digest(result) == digest(read(ROOT / "transfer.json")), "different transfer")
    print(json.dumps(result["totals"], sort_keys=True))


if __name__ == "__main__":
    main()
