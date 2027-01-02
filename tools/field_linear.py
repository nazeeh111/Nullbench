"""Small certificates against all affine trims, and a guarded minimum-piece receiver.

Coordinates are integers in thousandths of a reported code or millivolt.
All proofs use integers and rational numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from nullbench.model import require


@dataclass(frozen=True)
class Point:
    index: int
    x: int
    y: int


def ratio(q):
    return [q.numerator, q.denominator]


def lower(a, b, c, u):
    """Twice a necessary residual, before reference uncertainty, rounded down.

    Extreme middle interpolation weights occur by moving both endpoints
    together by u and the middle oppositely. All y radii are handled later.
    """
    dx = c.x - a.x
    if min(b.x - a.x, c.x - b.x) <= 2 * u or not a.y < b.y < c.y:
        return 0
    error = abs((b.y - a.y) * dx - (c.y - a.y) * (b.x - a.x))
    return max(0, error - 2 * u * (c.y - a.y)) // dx


def contradiction(points, u, reference, limit):
    """After removing any one observation the remaining three still conflict."""
    require(len(points) == 4 and len({p.index for p in points}) == 4, "four distinct settings")
    gaps = [max(0, lower(*group, u) - 2 * reference) // 2 for group in combinations(points, 3)]
    return dict(minimum_milli=min(gaps), subsets_milli=gaps, decisive=min(gaps) > limit)


def propose(points, u, reference, limit):
    """Exhaustively maximize the weakest triple using two pre-existing endpoint checks."""
    require(len(points) >= 4 and u >= 0 and reference >= 0 and limit > 0, "invalid price search")
    a, c = points[0], points[-1]
    require(c.x - a.x > 2 * u and c.y - a.y > 2 * reference, "unresolved endpoints")
    base = [lower(a, p, c, u) for p in points]
    count = 0
    feasible = 0
    best = None
    for i, j in combinations(range(1, len(points) - 1), 2):
        count += 1
        b, d = points[i], points[j]
        result = min(base[i], base[j], lower(a, b, d, u), lower(b, d, c, u))
        floor = max(0, result - 2 * reference) // 2
        if floor > limit:
            feasible += 1
        if best is None or floor > best[0]:
            best = floor, [a, b, d, c]
    group = best[1]
    require(contradiction(group, u, reference, limit)["minimum_milli"] == best[0], "different rank")
    return group, dict(
        searches=count,
        proven=feasible,
        added=2,
        erasure_budget=1,
        targets=[p.y for p in group],
        selection=[p.index for p in group],
        **contradiction(group, u, reference, limit),
    )


def can_fit(points, u, radius):
    """Independent optimistic check by intersecting half-lines for the slope.

    There is some measured coordinate in each box supporting a nonnegative
    line precisely when the largest lower intercept is no larger than the
    smallest upper intercept. Test every cross-pair, including each self pair.
    """
    floor = Fraction(0)
    ceiling = None
    for i in points:
        for j in points:
            den = i.x - j.x + 2 * u
            num = i.y - j.y - 2 * radius
            if den > 0:
                floor = max(floor, Fraction(num, den))
            elif den < 0:
                bound = Fraction(num, den)
                ceiling = min(ceiling, bound) if ceiling is not None else bound
            elif num > 0:
                return False
    return ceiling is None or floor <= ceiling


def affine_fit(points, u, limit):
    """One increasing or constant map valid for every raw mean in its error box.

    For an adversarial coordinate the endpoint order reverses compared with
    can_fit. Here the target values are exact digital commands.
    """
    floor = Fraction(0)
    ceiling = None
    for i in points:
        for j in points:
            den = i.x - j.x - 2 * u
            num = i.y - j.y - 2 * limit
            if den > 0:
                if num * floor.denominator > den * floor.numerator:
                    floor = Fraction(num, den)
            elif den < 0:
                if ceiling is None or num * ceiling.denominator > den * ceiling.numerator:
                    ceiling = Fraction(num, den)
            elif num > 0:
                return None
            if ceiling is not None and floor > ceiling:
                return None
    slope = (floor + ceiling) / 2 if ceiling is not None else floor
    a = max((p.y - limit - slope * (p.x - u) for p in points), default=0)
    b = min((p.y + limit - slope * (p.x + u) for p in points), default=0)
    require(a <= b, "contradictory feasible slope")
    return slope, (a + b) / 2


WIDTH = 128000
SLOTS = 32


def chunks(points, u):
    return [
        tuple(i for i, p in enumerate(points) if p.x + u >= k * WIDTH and p.x - u < (k + 1) * WIDTH)
        for k in range(SLOTS)
    ]


def partition(points, u, limit, cutoff=SLOTS):
    """Extend each constant address range as far as possible. Feasibility is hereditary."""
    items = chunks(points, u)
    regions = []
    k = 0
    while k < SLOTS:
        if len(regions) >= cutoff:
            return None
        first = k
        left = first + 1
        right = SLOTS
        longest = None
        while left <= right:
            j = (left + right) // 2
            indices = sorted(set().union(*items[k:j]))
            trial = affine_fit([points[i] for i in indices], u, limit)
            if trial is not None:
                longest = j, trial
                left = j + 1
            else:
                right = j - 1
        if longest is None:
            return None
        k, (slope, bias) = longest
        regions.append(dict(start=first, end=k, slope=ratio(slope), offset=ratio(bias)))
    return regions


def synthesize(points, u, limit):
    baseline = partition(points, u, limit)
    if baseline is None:
        return dict(status="impossible")
    lower = 0
    upper = limit
    while lower < upper:
        mid = (lower + upper) // 2
        if partition(points, u, mid, len(baseline)) is not None:
            upper = mid
        else:
            lower = mid + 1
    table = partition(points, u, upper)
    return dict(status="designed", pieces=len(table), guard=u, radius_milli=upper, program=table)


def grade(program, points, limit, u):
    rows = program["program"]
    require(
        rows[0]["start"] == 0
        and rows[-1]["end"] == SLOTS
        and all(x["start"] < x["end"] for x in rows)
        and all(a["end"] == b["start"] for a, b in zip(rows, rows[1:])),
        "invalid address partition",
    )
    worst = Fraction(-1)
    missed = []
    witness = None
    for p in points:
        distance = []
        for r in rows:
            lo = max(p.x - u, r["start"] * WIDTH)
            hi = min(p.x + u, r["end"] * WIDTH)
            if lo > hi or lo == hi == r["end"] * WIDTH:
                continue
            slope = Fraction(*r["slope"])
            bias = Fraction(*r["offset"])
            distance.extend(abs(slope * v + bias - p.y) for v in (lo, hi))
        require(distance, "uncovered code")
        peak = max(distance)
        if peak > limit:
            missed.append(p.index)
        if peak > worst:
            worst = peak
            witness = p.index
    return dict(
        settings=len(points),
        misses=missed,
        worst_index=witness,
        max_error_milli=ratio(worst),
        passed=not missed,
    )
