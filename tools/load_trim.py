"""Minimum number of contiguous correction bands on an observed I/Q grid.

The original three-tone transfer test remains frozen. This module is a
separate retrospective design using all observations, including failures.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from fractions import Fraction as Q
from pathlib import Path

from nullbench.model import digest, read, require
from nullbench.storage import put_once
from tools.load_geometry import C, lower
from tools.load_iq import (
    BAND,
    FIRST,
    FORECAST,
    GRID,
    LAST,
    LIMIT,
    RADIUS,
    RECEIPT,
    bench,
    bounds,
    ceiling,
    encode,
    lock,
    manufacturer,
    radius,
    ratios,
    repair,
    score,
)
from tools.load_plan import exact_file, integer, real

BITS = 8
LIMIT_PPM = 10000
RESULT = Path("output/loadline/iq-bands.json")


def exact_peak(r, c, u):
    """Outward maximum |(r+error-c)/(r+error+c)| via the image of a disk."""
    a, b = r - c, r + c
    den = b.sq() - u * u
    require(den > 0, "correction creates a pole")
    return ((a * b.conj() - u * u).bound() + 2 * u * c.bound()) / den


def coefficient(code):
    return C(*(Q(v, 2**BITS) for v in code))


def possible(signal, error):
    """All signed 10-bit complex words, pruned by a necessary nominal disk."""
    k = (1 + LIMIT**2) / (1 - LIMIT**2)
    w = signal.bound() * 2 * LIMIT / (1 - LIMIT**2)
    scale = 2**BITS

    def axis(x):
        return range(
            max(-2 * scale, math.ceil((k * x - w) * scale)),
            min(2 * scale - 1, math.floor((k * x + w) * scale)) + 1,
        )

    # Use integer comparisons of |m*(1-t²)-c*(1+t²)| + u*(1-t²) <= 2t|c|.
    base = math.lcm(scale, signal.x.denominator, signal.y.denominator, error.denominator)
    a, b = int(signal.x * base), int(signal.y * base)
    step = base // scale
    err = int(error * base)

    def cost(x, y):
        # A threshold of n millionths is exact. Squaring twice keeps the
        # certificate independent of numerical square root implementations.
        def fits(n):
            d = 10**12 - n * n
            k = 10**12 + n * n
            width = d * err
            dist = (a * d - x * k) ** 2 + (b * d - y * k) ** 2
            slack = (2_000_000 * n) ** 2 * (x * x + y * y) - dist - width * width
            return slack >= 0 and slack * slack >= 4 * width * width * dist

        if not fits(LIMIT_PPM):
            return None
        lo, hi = -1, LIMIT_PPM
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if fits(mid):
                hi = mid
            else:
                lo = mid
        return hi

    options = {}
    for x in axis(signal.x):
        for y in axis(signal.y):
            value = cost(x * step, y * step)
            if value is not None:
                options[x, y] = value
    return options


def menu(values, limit, bits=BITS):
    require(1 <= bits <= BITS, "unknown coefficient format")
    step = 2 ** (BITS - bits)
    return {c for c, v in values.items() if v <= limit and not (c[0] % step or c[1] % step)}


def segments(grid, limit, bits=BITS):
    """Longest feasible prefix. Any prefix of a feasible segment is feasible."""
    jobs = []
    active = None
    start = last = None
    for h, row in grid.items():
        choices = menu(row, limit, bits)
        if not choices:
            return None
        current = active.intersection(choices) if active else choices
        if not current:
            jobs.append((start, last))
            current = choices
            start = h
        if start is None:
            start = h
        active = current
        last = h
    jobs.append((start, last))
    return jobs


def price(grid, limit, bits=BITS):
    """Independent shortest-path check, retaining every possible current trim."""
    state = {}
    for values in reversed(list(grid.values())):
        extra = min(state.values(), default=0) + 1
        state = {v: min(extra, state.get(v, extra)) for v in menu(values, limit, bits)}
        if not state:
            return None
    return min(state.values())


def optimum(grid):
    count = price(grid, LIMIT_PPM)
    if count is None:
        return None
    lo, hi = -1, LIMIT_PPM
    while hi - lo > 1:
        mid = (lo + hi) // 2
        chain = segments(grid, mid)
        if chain and len(chain) == count:
            hi = mid
        else:
            lo = mid
    require(
        price(grid, hi) == count and (price(grid, lo) or math.inf) > count,
        "minimax program differs",
    )
    return hi


def best(grid, start, end, limit):
    rows = [v for h, v in grid.items() if start <= h <= end]
    active = set.intersection(*(menu(v, limit) for v in rows))

    def key(c):
        grades = [row[c] for row in rows]
        return max(grades), sum(grades), c

    return min(active, key=key)


def program(r, uncertainty=RADIUS):
    integer(uncertainty, 0, 100000)
    require(
        1 <= len(r) <= 3000
        and list(r) == sorted(r)
        and all(type(h) is int and h > 0 and Q(1, 16) <= v.sq() <= 4 for h, v in r.items()),
        "expected sorted positive frequencies, ratio magnitude 0.25 to 2",
    )
    points = {h: possible(v, radius(v, uncertainty)) for h, v in r.items()}
    costs = {}
    for bits in range(4, BITS + 1):
        path = segments(points, LIMIT_PPM, bits)
        costs[str(bits)] = price(points, LIMIT_PPM, bits)
        require(costs[str(bits)] == (len(path) if path else None), "segment count differs")
    result = dict(
        format="nullbench-trim/1",
        armed=False,
        frequencies=len(r),
        radius_ppm=uncertainty,
        limit_ppm=LIMIT_PPM,
        denominator=2**BITS,
        minimum_bands=costs,
        bands=[],
    )
    threshold = optimum(points)
    if threshold is None:
        return dict(
            **result,
            status="insufficient-precision",
            unassignable=[h for h, v in points.items() if not v],
        )
    change = []
    for a, b in segments(points, threshold):
        code = best(points, a, b, threshold)
        c = coefficient(code)
        seen = 0
        for h, v in r.items():
            if not a <= h <= b:
                continue
            upper_bound = math.ceil(10**6 * exact_peak(v, c, radius(v, uncertainty)))
            require(
                upper_bound <= threshold and upper_bound == points[h][code], "image bound mismatch"
            )
            seen += 1
            change.append(upper_bound)
        result["bands"].append(dict(first_mhz=a, last_mhz=b, samples=seen, word=list(code)))
    require(max(change) == threshold and len(change) == len(r), "incomplete minimax table")
    return dict(**result, status="covered", worst_upper_ppm=threshold)


def code_at(result, h):
    entry = next(e for e in result["bands"] if e["first_mhz"] <= h <= e["last_mhz"])
    return coefficient(entry["word"])


def evaluate(r, probe):
    result = program(r)
    endpoints = [FIRST, LAST]
    hi = max(endpoints, key=lambda x: ceiling(r[x], r[probe], RADIUS))
    c = (r[FIRST] + r[LAST]) / 2
    # Project an outer disk for each possible constant onto the line joining
    # the most widely separated centers. Disjoint projections prove impossibility.
    a, b = r[hi], r[probe]
    z = b - a
    length = lower(z.sq())
    k = (1 + LIMIT**2) / (1 - LIMIT**2)
    q = 2 * LIMIT / (1 - LIMIT**2)
    bands = []
    for m in [FIRST, LAST, probe]:
        v = r[m]
        location = k * ((v - a) * z.conj()).x / length
        # Scale the radius by an upper bound on the projection vector's length.
        size = (q * v.bound() + (k + q) * radius(v, RADIUS)) * z.bound() / length
        bands.append(
            dict(
                mhz=m,
                lo=math.floor((location - size) * 10**6),
                hi=math.ceil((location + size) * 10**6),
            )
        )
    gap = bands[-1]["lo"] - min(b["hi"] for b in bands[:-1])
    require(gap > 0, "displayed intervals failed to separate")

    def ppm(x):
        return math.ceil(x * 10**6)

    curves = []
    for h in BAND:
        v = r[h]
        curves.append(
            [
                ppm(bounds(v, c, RADIUS)[1]),
                ppm(bounds(v, repair(r, h, probe), RADIUS)[1]),
                ppm(exact_peak(v, code_at(result, h), radius(v, RADIUS))),
            ]
        )
    return dict(
        schedule=result,
        projections=bands,
        gap_ppm=gap,
        limits=["fixed", "quadratic", "switched"],
        upper_ppm=curves,
    )


def trial(root):
    version = lock()
    choice = read(FORECAST)
    check = read(RECEIPT)
    f = choice["study"]["setting_mhz"]
    require(
        check["selection"] == digest(choice) and check["protocol"] == version,
        "different held-out record",
    )
    sources = {}
    for label, waves, prior in (
        ("reference", manufacturer(root), choice),
        ("repeat", bench(root)[0], check),
    ):
        require(digest(score(waves, f)) == digest(prior["study"]), "transfer scores have changed")
        data = ratios(waves)
        sources[label] = {}
        for k, row in data.items():
            if k == "input":
                result = evaluate(row, f)
            else:
                result = dict(schedule=program(row))
            sources[label][k] = result
            print(
                label,
                k,
                result["schedule"]["minimum_bands"],
                result["schedule"].get("worst_upper_ppm"),
                flush=True,
            )
    return dict(
        format="nullbench-trim-study/1",
        protocol=version,
        setting_mhz=f,
        evidence="retrospective-grid",
        sources=sources,
    )


def csv_input(path):
    data = exact_file(path.parent, path.name)
    rows = csv.reader(data.splitlines(), strict=True)
    require(
        next(rows, None) == ["mhz", "i_real", "i_imag", "q_real", "q_imag"],
        "incorrect measurement header",
    )
    points = {}
    for row in rows:
        require(
            len(row) == 5 and row[0].isascii() and row[0].isdigit() and len(row[0]) <= 7,
            "invalid frequency",
        )
        h = int(row[0])
        require(h > 0 and h not in points, "duplicate or negative frequency")
        a, b, c, d = map(real, row[1:])
        z = C(c, d)
        require(z.sq() > 0, "zero Q channel")
        value = C(a, b) / z
        points[h] = C(Q(round(value.x * GRID), GRID), Q(round(value.y * GRID), GRID))
    return dict(sorted(points.items()))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--download", action="store_true")
    src.add_argument("--from-dir", type=Path)
    src.add_argument(
        "--csv", type=Path, help="paired complex transfer readings on a common MHz grid"
    )
    p.add_argument("--ppm", default=RADIUS, type=int, help="assumed relative ratio error for --csv")
    p.add_argument("--write", type=Path)
    args = p.parse_args(argv)
    if args.csv:
        result = program(csv_input(args.csv), args.ppm)
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        require(args.ppm == RADIUS, "use --csv for another error allowance")
        result = trial(args.from_dir)
    if args.write:
        put_once(args.write, encode(result))
    elif not args.csv:
        require(digest(result) == digest(read(RESULT)), "trim schedule differs")


if __name__ == "__main__":
    main()
