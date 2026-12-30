"""A phase-free obstruction to a single gain setting.

Two positive output powers per frequency suffice. A common, unknown
multiplicative channel ratio cancels. Input power may vary by frequency
but must be common to the two readings at each frequency.
"""

from __future__ import annotations

import argparse
import csv
import math
from fractions import Fraction as Q
from pathlib import Path

from nullbench.model import digest, read, require
from nullbench.storage import put_once
from tools.load_balance import PROBE
from tools.load_geometry import lower, upper
from tools.load_iq import FIRST, LAST, PAIRS, RADIUS, bench, encode, lock, manufacturer
from tools.load_plan import MILLION, exact_file, integer, real

LIMIT = 10000
OUTPUT = Path("output/loadline/iq-power.json")


def apart(big, small, limit, error):
    """Square both sides of the necessary overlap inequality. No square roots."""
    a = big.numerator * small.denominator
    b = small.numerator * big.denominator
    return (
        a * (MILLION - error) ** 2 * (MILLION - limit) ** 4
        > b * (MILLION + error) ** 2 * (MILLION + limit) ** 4
    )


def last_true(fn):
    """Greatest whole ppm still strictly excluded, or None if none is."""
    if not fn(0):
        return None
    lo, hi = 0, MILLION
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if fn(mid):
            lo = mid
        else:
            hi = mid
    return lo


def evaluate(points, ppm=RADIUS, limit=LIMIT):
    """Find a minimal two-frequency proof or leave this property unresolved."""
    integer(ppm, 0, MILLION - 1)
    integer(limit, 1, MILLION - 1)
    require(2 <= len(points) <= 10000, "supply two or more power pairs")
    ratios = {}
    for h, (i, j) in sorted(points.items()):
        integer(h, 1, 10**8)
        require(
            all(isinstance(v, (int, Q)) and not isinstance(v, bool) and v > 0 for v in (i, j)),
            "positive rational linear powers required",
        )
        ratios[h] = Q(i, j)
    low = min(ratios, key=ratios.get)
    high = max(ratios, key=ratios.get)
    a, b = ratios[high], ratios[low]
    separation = apart(a, b, limit, ppm)
    critical = last_true(lambda eps: apart(a, b, limit, eps))
    floor = last_true(lambda target: apart(a, b, target, ppm))
    # Scale out the smaller observed amplitude ratio. These are outward
    # containing intervals, only for display. The exact test is above.
    spread = Q(MILLION + limit, MILLION - limit)
    lo = Q(MILLION - ppm, MILLION)
    hi = Q(MILLION + ppm, MILLION)
    bars = [
        dict(
            mhz=h,
            lo=math.floor(MILLION * lower(t / b) * lo / spread),
            hi=math.ceil(MILLION * upper(t / b) * hi * spread),
        )
        for h, t in ratios.items()
    ]
    return dict(
        format="nullbench-power-result/1",
        armed=False,
        amplitude_error_ppm=ppm,
        limit_ppm=limit,
        decision="fixed-gain-excluded" if separation else "unresolved",
        lower_image_ppm=floor,
        largest_excluding_error_ppm=critical,
        sufficient_mhz=sorted((low, high)) if separation else [],
        minimum_scalar_readings=4 if separation else None,
        normalized_intervals=bars,
        physical_confirmation=False,
    )


def load_csv(path):
    rows = csv.reader(exact_file(path.parent, path.name).splitlines(), strict=True)
    require(next(rows, None) == ["mhz", "i_power", "q_power"], "expected mhz,i_power,q_power")
    points = {}
    for row in rows:
        require(
            len(row) == 3 and row[0].isascii() and row[0].isdigit() and len(row[0]) <= 8,
            "expected integer MHz and two output powers",
        )
        h = int(row[0])
        require(h not in points, "duplicate frequency")
        points[h] = real(row[1]), real(row[2])
    return points


def project(waves, key):
    a, b = PAIRS[key]

    def power(v):
        # Use only individual scalar powers after port calibration.
        return Q(round((v.real**2 + v.imag**2) * 10**12), 10**12)

    return {h: (power(waves[a][h]), power(waves[b][h])) for h in (FIRST, PROBE, LAST)}


def study(root):
    version = lock()
    material = {}
    for name, waves in (("reference", manufacturer(root)), ("repeat", bench(root)[0])):
        rows = {}
        for k in PAIRS:
            points = project(waves, k)
            r = evaluate(points)
            reduced = {h: p for h, p in points.items() if h != PROBE}
            require(
                evaluate(reduced)["decision"] == "unresolved" and PROBE in r["sufficient_mhz"],
                "edge-only screen or new obstruction changed",
            )
            subset = {h: points[h] for h in r["sufficient_mhz"]}
            require(
                evaluate(subset)["lower_image_ppm"] == r["lower_image_ppm"], "invalid reduced test"
            )
            # Vary source level and fixed channel gains. The whole receipt
            # must be invariant, including its exact sensitivity threshold.
            altered = {h: (u * h * 3, v * h * 37) for h, (u, v) in points.items()}
            require(evaluate(altered) == r, "unknown fixed gain did not cancel")
            fixed_pair = {h: points[h] for h in (FIRST, PROBE)}
            r["same_pair"] = evaluate(fixed_pair)
            rows[k] = r
        material[name] = rows
    return dict(
        format="nullbench-power-study/1",
        kind="post-transfer",
        phase="arbitrary-per-frequency",
        protocol=version,
        added_mhz=PROBE,
        sources=material,
        test=dict(
            mode="offline",
            armed=False,
            mhz=[FIRST, PROBE],
            outputs=["i_power", "q_power"],
            ratios="linear output powers, same drive and stable detection path",
            max_image_ppm=LIMIT,
            amplitude_error_ppm=RADIUS,
        ),
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv", type=Path)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--ppm", type=int, default=RADIUS, help="error in the relative amplitude ratio")
    p.add_argument(
        "--limit", type=int, default=LIMIT, help="maximum image in millionths of desired amplitude"
    )
    p.add_argument("--write", type=Path)
    a = p.parse_args(argv)
    if a.csv:
        value = evaluate(load_csv(a.csv), a.ppm, a.limit)
        print(encode(value).decode(), end="")
    else:
        require((a.ppm, a.limit) == (RADIUS, LIMIT), "use CSV for another contract")
        value = study(a.from_dir)
        for name, s in value["sources"].items():
            result = s["input"]
            print(
                name,
                result["sufficient_mhz"],
                result["decision"],
                result["lower_image_ppm"],
                "ppm unavoidable, last error ppm",
                result["largest_excluding_error_ppm"],
            )
        if not a.write:
            require(digest(value) == digest(read(OUTPUT)), "different scalar witness")
    if a.write:
        put_once(a.write, encode(value))
    if a.csv:
        return 1 if value["decision"] == "fixed-gain-excluded" else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
