"""Learn one dimensionless alarm without pooling any target-cell statistics."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from fractions import Fraction
from itertools import combinations
from statistics import median

from nullbench.model import require
from tools.field_pair import (
    BASE,
    GRID,
    Projection,
    capacity_flags,
    exposure,
    first_run,
    span,
)

SCALE = 1000000
HORIZON = 60


def normalize(spec, center, x):
    """Lower and upper positive change as integer parts per million.

    For a positive threshold one can truncate the signed numerator at
    zero. The bounded absolute denominator uses the same initial median.
    """
    half = spec.radius // 2
    require(abs(center) > half, "ambiguous normalization")
    lo = max(0, x - center - spec.radius) * SCALE // (abs(center) + half)
    hi = -(-(max(0, x - center + spec.radius) * SCALE) // (abs(center) - half))
    return lo, hi


def predict_ratio(model, values):
    spec = Projection(**model["projection"])
    t = model["threshold_ppm"]
    require(type(t) is int and t >= 0, "invalid cutoff")
    sample = []
    history = []
    nearest = None
    count = 0
    for j, (high, low) in enumerate(values):
        require(type(high) is int and type(low) is int, "integer input required")
        count += 1
        point = spec.value(high, low)
        if j < BASE:
            sample.append(point)
            if j + 1 == BASE:
                center = median(sample)
                if abs(center) <= spec.radius // 2:
                    return dict(
                        at=None, observations=count, eligible=False, excess_ppm=None, values=[]
                    )
            continue
        lo, _ = normalize(spec, center, point)
        history = (history + [lo])[-3:]
        if len(history) == 3:
            clearance = min(history) - t
            nearest = clearance if nearest is None else max(nearest, clearance)
            if clearance > 0:
                return dict(
                    at=j, observations=count, eligible=True, excess_ppm=clearance, values=history
                )
    require(count >= BASE + 3, "missing calibration")
    return dict(at=None, observations=count, eligible=True, excess_ppm=nearest, values=[])


def call(model, rows):
    p = Projection(**model["projection"])
    offset = 0 if p.axis == "real" else len(GRID)
    return predict_ratio(model, ((r[p.high + offset], r[p.low + offset]) for r in rows))


def training_labels(t, uah):
    require(len(t) == len(uah) and all(x < y for x, y in zip(t, t[1:])), "bad learning sequence")
    low = capacity_flags(uah)[1]
    hit = first_run(low, BASE)
    good = [False] * len(t)
    for i in range(BASE + 2, len(t) - 3):
        good[i] = all(low[i + 1 : i + 4]) and t[i + 3] - t[i] == 3
    return good, hit


def fit_rule(spec, series):
    """Smallest nonnegative integer cutoff excluding all negative windows."""
    ceiling = 0
    marks = []
    for rows, (admissible, hit) in series:
        curve = [spec.read(row) for row in rows]
        m = median(curve[:BASE])
        if abs(m) <= spec.radius // 2:
            return None
        low = []
        a = b = 0
        for j in range(BASE, len(curve)):
            lo, hi = normalize(spec, m, curve[j])
            if j >= BASE + 2 and not admissible[j]:
                ceiling = max(ceiling, min(a, b, hi))
            low.append(lo)
            a, b = b, hi
        marks.append((admissible, hit, low))
    calls = []
    lag = []
    timely = 0
    for labels, hit, curve in marks:
        first = first_run([v > ceiling for v in curve])
        if first is None:
            calls.append(None)
            continue
        at = first + BASE
        require(labels[at] and hit is not None, "unsupported training claim")
        delay = at - (hit - 2)
        lag.append(delay)
        timely += delay <= HORIZON
        calls.append(at)
    return dict(
        projection=asdict(spec),
        threshold_ppm=ceiling,
        training_calls=calls,
        confirmed=len(lag),
        timely=timely,
        total_lag=sum(lag),
        per_scan_us=span(exposure((spec.high, spec.low))),
    )


def train(data):
    series = []
    for rows, times, cap in data:
        require(len(times) == len(rows), "missing pilot data")
        series.append((rows, training_labels(times, cap)))
    tally = Counter()
    optimum = None
    key = None
    for high, low in combinations(range(len(GRID)), 2):
        for axis in ("real", "quadrature"):
            for direction in (-1, 1):
                spec = Projection(high, low, axis, direction)
                fit = fit_rule(spec, series)
                if not fit:
                    tally["ambiguous"] += 1
                    continue
                tally[str(fit["timely"])] += 1
                rank = (
                    -fit["timely"],
                    -fit["confirmed"],
                    Fraction(*fit["per_scan_us"]),
                    fit["total_lag"],
                )
                if key is None or rank < key:
                    key = rank
                    optimum = fit
    require(optimum is not None, "no admissible policy")
    require(
        [call(optimum, row[0])["at"] for row in series] == optimum["training_calls"],
        "online discrepancy",
    )
    return dict(ranking=dict(tally), plan=optimum)
