"""An independent standard for the fixture model, using archived one-port data.

No Touchstone files are distributed. Only the 18 individually pinned single-
port traces in bench/load-rf.json are accepted. Estimates are dimensionless
reflection errors expressed in millionths of one unit of reflection.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from collections import Counter
from fractions import Fraction as Q
from math import ceil, isfinite
from pathlib import Path
from urllib.request import urlopen

from nullbench.model import digest, read, require
from nullbench.storage import put_once
from tools.load_closure import gradient, pairs, project, relation
from tools.load_geometry import C

PROTOCOL = "bench/load-rf-lock.json"
CATALOG = "bench/load-rf.json"
RECEIPT = "output/loadline/standards.json"
LEVELS = (100, 1000, 5000, 10000, 25000, 50000)
SOURCE = "https://raw.githubusercontent.com/scikit-rf/scikit-rf/"
REV = "280c1eed543b533537c0e7e7d3aba9b43590dee3"
ROOT = "doc/source/examples/metrology/oneport_tiered_calibration/"


def fingerprint():
    files = (
        CATALOG,
        "docs/LOAD-RF-PROTOCOL.md",
        "tools/load_rf.py",
        "tools/load_geometry.py",
        "tools/load_closure.py",
    )
    return dict(
        format="loadline-rf/1",
        files={p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in files},
    )


def lock():
    record = read(PROTOCOL)
    require(record == fingerprint(), "different calibration protocol")
    return digest(record)


def parse(raw):
    trace = []
    header = False
    for line in raw.decode("ascii").splitlines():
        data = line.split("!")[0].strip()
        if not data:
            continue
        if data.startswith("#"):
            fields = data.upper().split()
            require(
                not header
                and not trace
                and fields[:5] == ["#", "GHZ", "S", "RI", "R"]
                and len(fields) == 6
                and Q(fields[5]) == 50,
                "unknown single-port header",
            )
            header = True
            continue
        f, a, b = map(Q, data.split())
        require(header and f == 500 + Q(5 * len(trace), 8), "different frequency grid")
        trace.append(C(a, b))
    require(len(trace) == 401, "short sweep")
    return trace


def member(name, catalog, root=None):
    require(
        catalog["commit"] == REV
        and catalog["prefix"] == ROOT
        and ".." not in name
        and name.startswith(("tier1/", "tier2/")),
        "different data source",
    )
    pin = catalog["members"][name]
    size = pin["bytes"]
    require(0 < size < 20000, "unexpected file size")
    if root is None:
        with urlopen(SOURCE + REV + "/" + ROOT + name, timeout=35) as response:
            raw = response.read(size + 1)
    else:
        raw = (Path(root) / name).read_bytes()
    blob = b"blob " + str(len(raw)).encode() + b"\0" + raw
    require(
        len(raw) == size and hashlib.sha1(blob).hexdigest() == pin["blob"],
        "different standard " + name,
    )
    return parse(raw)


def records(tier, root=None):
    meta = read(CATALOG)
    names = ["ds", "load", "ro", "short"] if tier == 1 else ["ds" + str(i) for i in range(1, 6)]
    a = [member(f"tier{tier}/ideals/{s}.s1p", meta, root) for s in names]
    b = [
        member(f"tier{tier}/measured/{s}" + (",0" if tier == 2 else "") + ".s1p", meta, root)
        for s in names
    ]
    return zip(zip(*a), zip(*b), strict=True)


def coeff(x):
    return (x[3] - x[0]) * (x[1] - x[2]), (x[3] - x[2]) * (x[1] - x[0])


def ordered(n, base):
    return (*base, *(i for i in range(n) if i not in base))


def select(x, target=None):
    """Minimize the worst identity-map linear interpolation error amplification."""

    def criterion(base):
        def condition(t):
            total = 0
            for i in base:
                p, j = [h for h in base if h != i]
                total += (((x[t] - x[p]) * (x[t] - x[j])) / ((x[i] - x[p]) * (x[i] - x[j]))).bound()
            return total

        if target is not None:
            return condition(target), base
        return max(condition(t) for t in range(len(x)) if t not in base), base

    return min(itertools.combinations([i for i in range(len(x)) if i != target], 3), key=criterion)


def ppm(z):
    return ceil(z.bound() * 1_000_000)


def calibrate(x, start):
    require(len(set(start)) == 3, "singular calibration")
    return (*start, *(project(*coeff((*x[:3], v)), start) for v in x[3:]))


def quad(x, indices):
    a, b = coeff([x[i] for i in indices])
    return {(indices[i], indices[j]): z for i, j, z in pairs(a, b)}


def excluded(y, poly):
    """A rigorous lower bound on the required uniform disk radius, in whole ppm."""
    g = [C(0)] * len(y)
    f = C(0)
    h = Q(0)
    for (i, j), v in poly.items():
        f += v * y[i] * y[j]
        g[i] += v * y[j]
        g[j] += v * y[i]
        h += v.bound()
    a = sum(z.bound() for z in g)
    v = f.sq()
    if not v:
        return 0

    # If measured f cannot be erased by the entire first + second order
    # perturbation, no common projective map can meet these disks.
    def impossible(k):
        r = Q(k, 10**6)
        return (a * r + h * r * r) ** 2 < v

    lo, hi = 0, 1
    while impossible(hi):
        hi *= 2
    while hi - lo > 1:
        k = (hi + lo) // 2
        if impossible(k):
            lo = k
        else:
            hi = k
    return hi


def rounded(z):
    require(isfinite(z.real) and isfinite(z.imag), "unstable fit")
    return C(Q(round(z.real * 10**12), 10**12), Q(round(z.imag * 10**12), 10**12))


def linear(g, f):
    """Iteratively reweight a tiny complex linear solve. It only proposes witnesses."""
    n = len(g[0])
    weights = [1.0] * n
    direction = [0j] * len(g)
    delta = [0j] * n
    for _ in range(24):

        def entry(i, j):
            return sum(z * w * t.conjugate() for z, w, t in zip(g[i], weights, g[j]))

        a = entry(0, 0).real
        if len(g) == 1:
            if a <= 1e-30:
                break
            direction = [f[0] / a]
        else:
            b, d = entry(0, 1), entry(1, 1).real
            det = a * d - abs(b) ** 2
            if det <= 1e-14 * a * d or det <= 1e-35:
                break
            direction = [(d * f[0] - b * f[1]) / det, (a * f[1] - b.conjugate() * f[0]) / det]
        normal = [sum(u.conjugate() * r for u, r in zip(col, direction)) for col in zip(*g)]
        delta = [-w * v for w, v in zip(weights, normal)]
        scale = max(map(abs, normal))
        if scale < 1e-18:
            break
        weights = [1 / max(1e-6, abs(v) / scale) for v in normal]
    return direction, delta


def refine(x, y):
    """Obtain a candidate dual combination and three-point fits of *all* standards."""
    a = [complex(z) for z in x]
    raw = [complex(z) for z in y]
    current = raw
    for _ in range(3):
        g, f = [], []
        for j in range(3, len(a)):
            idx = (0, 1, 2, j)
            p, b = coeff([a[i] for i in idx])
            v = [current[i] for i in idx]
            row = [0j] * len(x)
            for i, k in zip(idx, gradient(p, b, v)):
                row[i] = k
            g.append(row)
            f.append(relation(p, b, v) + sum(k * (r - z) for k, r, z in zip(row, raw, current)))
        d, step = linear(g, f)
        current = [z + t for z, t in zip(raw, step)]
        yield [rounded(t.conjugate()) for t in d], tuple(rounded(z) for z in current[:3])


def bracket(x, y):
    """Enclose the minimum over one *shared* map, without assuming an error distribution."""
    require(
        4 <= len(x) == len(y) <= 5 and len(set(x)) == len(x), "expected 4 or 5 distinct standards"
    )
    order = ordered(len(x), select(x))
    x, y = tuple(x[i] for i in order), tuple(y[i] for i in order)
    lower = max(excluded(y, quad(x, k)) for k in itertools.combinations(range(len(x)), 4))

    def feasible(start):
        fit = calibrate(x, start)
        return max(ppm(u - v) for u, v in zip(fit, y))

    upper = feasible(y[:3])
    for iteration, (dual, start) in enumerate(refine(x, y)):
        if iteration == 0 and len(y) == 5:
            poly = {}
            for i, d in enumerate(dual):
                for k, v in quad(x, (0, 1, 2, 3 + i)).items():
                    poly[k] = poly.get(k, C(0)) + d * v
            lower = max(lower, excluded(y, poly))
        if len(set(start)) == 3:
            try:
                upper = min(upper, feasible(start))
            except ZeroDivisionError:
                pass
    require(lower <= upper, "inconsistent projective bounds")
    return lower, upper


def summary(values):
    v = sorted(values)
    n = len(v)
    require(n, "empty results")
    return dict(count=n, median=v[(n - 1) // 2], p95=v[(95 * n - 1) // 100], maximum=v[-1])


def evaluate(points):
    matched = []
    matched_fixed = []
    random_order = []
    baseline = []
    proposed = []
    choices = Counter()
    bounds = []
    for x, y in points:
        best = select(x)
        choices["-".join(str(i + 1) for i in best)] += 1
        for base, target in (((0, 1, 2), baseline), (best, proposed)):
            o = ordered(len(y), base)
            fit = calibrate([x[i] for i in o], tuple(y[i] for i in base))
            target.extend(ppm(v - y[i]) for v, i in zip(fit[3:], o[3:]))
        for i in range(len(x)):
            candidates = list(itertools.combinations([j for j in range(len(x)) if j != i], 3))

            def error(base):
                return ppm(
                    project(*coeff((*[x[j] for j in base], x[i])), [y[j] for j in base]) - y[i]
                )

            values = {k: error(k) for k in candidates}
            matched.append(values[select(x, i)])
            matched_fixed.append(values[candidates[0]])
            random_order.extend(values.values())
        bounds.append(bracket(x, y))

    def report(values):
        return dict(**summary(values), within={str(t): sum(v <= t for v in values) for t in LEVELS})

    return dict(
        fixed=report(baseline),
        selected=report(proposed),
        triples=dict(choices),
        same_target=dict(
            fixed=report(matched_fixed),
            selected=report(matched),
            all_orders=report(random_order),
            improved=sum(a < b for a, b in zip(matched, matched_fixed)),
            tied=sum(a == b for a, b in zip(matched, matched_fixed)),
        ),
        all_standards=dict(
            lower=summary([a for a, b in bounds]),
            upper=summary([b for a, b in bounds]),
            gap=summary([b - a for a, b in bounds]),
            groups20=[
                dict(
                    count=len(part),
                    median_lower=summary([a for a, b in part])["median"],
                    median_upper=summary([b for a, b in part])["median"],
                )
                for k in range(0, 400, 20)
                for part in [bounds[k : k + 20 if k < 380 else 401]]
            ],
            levels={
                str(t): dict(
                    compatible=sum(b <= t for a, b in bounds),
                    incompatible=sum(a > t for a, b in bounds),
                    open=sum(a <= t < b for a, b in bounds),
                )
                for t in LEVELS
            },
        ),
    ), bounds


def diagnose(x, y):
    """Recruit four standards as an independent check on the omitted fifth."""
    leave = []
    naive = []
    for i in range(5):
        a = x[:i] + x[i + 1 :]
        b = y[:i] + y[i + 1 :]
        leave.append(bracket(a, b))
        order = select(a)
        estimate = project(*coeff((*[a[k] for k in order], x[i])), [b[k] for k in order])
        naive.append(ppm(y[i] - estimate))
    return leave, max(range(5), key=naive.__getitem__)


def inject(points, bounds, synthetic):
    levels = (5000, 10000, 25000)

    def empty():
        return dict(trials=0, identified=0, wrong=0, ambiguous=0, largest_residual_correct=0)

    out = {str(t): empty() for t in levels}
    for index, (x, y) in enumerate(points):
        if index % 10:
            continue
        if synthetic:
            y = tuple(
                C(Q(3, 100), Q(5, 100))
                + C(Q(78, 100), Q(-12, 100)) * v / (1 - C(Q(8, 100), Q(1, 100)) * v)
                for v in x
            )
        use = [k for k in levels if synthetic or bounds[index][1] <= k]
        if not use:
            continue
        for i in range(5):
            altered = list(y)
            altered[i] += (C(Q(1, 8)) * C(0, 1) if (i + index // 10) % 2 else C(Q(1, 8))) * (
                -1 if i % 2 else 1
            )
            leave, winner = diagnose(x, tuple(altered))
            for k in use:
                entry = out[str(k)]
                entry["trials"] += 1
                entry["largest_residual_correct"] += int(winner == i)
                candidates = [j for j, (a, b) in enumerate(leave) if a <= k]
                if len(candidates) == 1 and leave[candidates[0]][1] <= k:
                    key = "identified" if candidates == [i] else "wrong"
                else:
                    key = "ambiguous"
                entry[key] += 1
    return out


def study(root=None, pilot=False):
    result = dict(
        unit="millionths of absolute reflection", plane1=evaluate(list(records(1, root)))[0]
    )
    if not pilot:
        result["protocol"] = lock()
        points = list(records(2, root))
        result["plane2"], bounds = evaluate(points)
        result["injection_on_measurements"] = inject(points, bounds, False)
        result["injection_on_simulation"] = inject(points, bounds, True)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--download", action="store_true", help="read pinned standards in memory")
    source.add_argument("--from-dir", type=Path)
    p.add_argument("--pilot", action="store_true", help="use only tier 1")
    p.add_argument("--write", type=Path, help="write derived metrics once instead of comparing")
    args = p.parse_args()
    require(not (args.pilot and args.write), "pilot is display only")
    result = study(args.from_dir, args.pilot)
    if args.write:
        put_once(args.write, (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    elif not args.pilot:
        require(digest(result) == digest(read(RECEIPT)), "different calibration result")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
