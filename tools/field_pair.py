"""Synthesize an impedance alarm with a price certificate from one cell.

The kernel sees only selected impedance columns. Time in this cost model is
three sinusoid periods per tone, with no claim about hardware settling.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from fractions import Fraction
from itertools import combinations
from statistics import median

from nullbench.model import require

# Nominal microhertz are unnecessary. Even 0.999 Hz is exact in millihertz.
GRID = (
    10000000,
    7500000,
    5620000,
    4220000,
    3160000,
    2370000,
    1780000,
    1330000,
    1000000,
    750000,
    564000,
    422000,
    316000,
    237000,
    178000,
    135000,
    102000,
    75000,
    56200,
    42200,
    31600,
    23700,
    17800,
    13300,
    10000,
    7500,
    5620,
    4220,
    3160,
    2370,
    1780,
    1330,
    999,
)
BASE = 5
NOISE = 25000  # nanohms per component
TOLERANCE = 20000  # microamp hours per capacity reading
LATENCY = 30
REQUIRED = 3


def exposure(indices):
    return sum((Fraction(3000000000, GRID[i]) for i in indices), Fraction())


def span(q):
    return [q.numerator, q.denominator]


@dataclass(frozen=True)
class Projection:
    high: int
    low: int
    axis: str
    sign: int

    def __post_init__(self):
        require(
            0 <= self.high < self.low < len(GRID)
            and self.axis in ("real", "quadrature")
            and self.sign in (-1, 1),
            "bad projection",
        )

    @property
    def factor(self):
        return GRID[self.high] if self.axis == "real" else GRID[self.low]

    @property
    def factor_high(self):
        return GRID[self.high]

    @property
    def radius(self):
        # Both the observed feature and the initial median may be offset.
        return 2 * NOISE * (self.factor_high + self.factor)

    def value(self, high, low):
        return self.sign * (low * self.factor_high - high * self.factor)

    def read(self, vector):
        k = 0 if self.axis == "real" else len(GRID)
        return self.value(vector[k + self.high], vector[k + self.low])


def first_run(good, start=0, n=REQUIRED):
    streak = 0
    for j in range(start, len(good)):
        streak = streak + 1 if good[j] else 0
        if streak == n:
            return j
    return None


def capacity_flags(uah, allowance=TOLERANCE):
    require(
        len(uah) >= BASE + 6 and all(type(v) is int and 0 < v <= 10000000 for v in uah),
        "invalid capacity",
    )
    ref = median(uah[:BASE])
    return ref, [5 * (v + allowance) < 4 * (ref - allowance) for v in uah]


def margin(scores, first, last):
    """Best worst-sample value in any legal three-observation window."""
    require(last >= first + 2, "short training horizon")
    return max(min(scores[i - 2 : i + 1]) for i in range(first + 2, last + 1))


def candidate(spec, values, start, stop):
    zero = median(values[:BASE])
    delta = [v - zero for v in values]
    threshold = max(0, max(delta[:start])) + spec.radius
    gap = margin(delta, start, stop) - threshold - spec.radius
    if gap <= 0:
        return None
    at = first_run([z > threshold + spec.radius for z in delta], BASE)
    require(at is not None and start + 2 <= at <= stop, "invalid fit")
    return dict(
        projection=asdict(spec),
        threshold=threshold,
        guard=spec.radius,
        at=at,
        gap=gap,
        per_scan_us=span(exposure((spec.high, spec.low))),
    )


def train(rows, capacities):
    _, fail = capacity_flags(capacities)
    hit = first_run(fail, BASE)
    require(hit is not None and len(fail) == len(rows), "no capacity transition")
    start = hit - 2
    stop = min(len(fail) - 4, start + LATENCY)
    require(all(fail[start : stop + 4]), "unstable calibration failure")
    options = []
    for h, l in combinations(range(len(GRID)), 2):
        for axis in ("real", "quadrature"):
            for sign in (-1, 1):
                spec = Projection(h, l, axis, sign)
                opt = candidate(spec, [spec.read(v) for v in rows[: stop + 1]], start, stop)
                if opt is not None:
                    options.append(opt)
    require(options, "no feasible two-tone plan")

    def time(row):
        return Fraction(*row["per_scan_us"])

    def strength(row):
        return Fraction(row["gap"], GRID[row["projection"]["high"]])

    fast = min(options, key=lambda item: (time(item), -strength(item), item["at"]))
    robust = min(options, key=lambda item: (-strength(item), time(item), item["at"]))
    cheaper = sum(exposure(pair) < time(fast) for pair in combinations(range(len(GRID)), 2))
    return dict(
        start=start,
        last=stop,
        projections=len(GRID) * (len(GRID) - 1) * 2,
        feasible=len(options),
        cheaper_pairs=cheaper,
        full_us=span(exposure(range(len(GRID)))),
        plans=dict(fast=fast, separation=robust),
    )


def apply_plan(model, readings):
    """Read until the first alarm. Input is an iterator of exactly two scalar readings per visit."""
    spec = Projection(**model["projection"])
    require(spec.radius == model["guard"], "changed allowance")
    window = []
    zero = None
    streak = 0
    nearest = None
    samples = 0
    for j, (high, low) in enumerate(readings):
        require(type(high) is int and type(low) is int, "integer impedance required")
        samples += 1
        score = spec.value(high, low)
        if j < BASE:
            window.append(score)
            if len(window) == BASE:
                zero = median(window)
                window = []
            continue
        score -= zero
        clearance = score - model["threshold"] - spec.radius
        streak = streak + 1 if clearance > 0 else 0
        window = (window + [score])[-REQUIRED:]
        if len(window) == REQUIRED:
            weak = min(window) - model["threshold"] - spec.radius
            if nearest is None or weak > nearest:
                nearest = weak
        if streak == REQUIRED:
            return dict(at=j, observations=samples, excess=nearest, values=window)
    require(samples >= BASE + REQUIRED, "short series")
    return dict(at=None, observations=samples, excess=nearest, values=[])


def predict(model, rows):
    s = Projection(**model["projection"])
    k = 0 if s.axis == "real" else len(GRID)
    return apply_plan(model, ((row[k + s.high], row[k + s.low]) for row in rows))


def verify(decision, uah, cycles):
    ref, fail = capacity_flags(uah)
    start = first_run(fail, BASE)
    at = decision["at"]
    require(
        len(uah) == len(cycles)
        and len(set(cycles)) == len(cycles)
        and all(b > a for a, b in zip(cycles, cycles[1:])),
        "invalid alignment",
    )
    if at is None:
        status = "no-alert" if start is None else "miss"
        block = []
    else:
        require(BASE + 2 <= at < len(cycles), "invalid alarm")
        block = uah[at + 1 : at + 4]
        if len(block) != 3 or any(cycles[j] != cycles[at] + j - at for j in range(at + 1, at + 4)):
            status = "incomplete"
        elif all(fail[at + 1 : at + 4]):
            status = "confirmed"
        else:
            status = "unconfirmed"
    return dict(
        reference_uah=ref,
        first_low_end=start,
        at=at,
        cycle=cycles[at] if at is not None else None,
        status=status,
        next_uah=block,
    )
