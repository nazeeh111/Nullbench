"""Price a digital return check in bytes per lane with a lost word and a bit error.

Use only the number of one bits in each captured byte. Within a lane,
at every possible trigger alignment in the trace, a live word pattern
must be at Hamming distance at least three from both constant streams
after deletion of one complete byte. No independence model is needed.
"""

from __future__ import annotations

from itertools import combinations

from nullbench.model import digest, require

WIDTH = 12
LANES = tuple(range(8, 16))
POPCOUNT = bytes(j.bit_count() for j in range(256))
FORMAT = "nullbench-gate-check/1"


def validate_mask(offsets):
    require(
        type(offsets) is list
        and 2 <= len(offsets) <= WIDTH
        and all(type(x) is int and 0 <= x < WIDTH for x in offsets)
        and offsets == sorted(set(offsets)),
        "invalid word offsets",
    )
    return offsets


def separated(bits):
    """Distance to the closest constant stream after the most informative byte is lost."""
    if len(bits) < 2:
        return 0
    total = sum(bits)
    return min(total - max(bits), 8 * (len(bits) - 1) - total + min(bits))


def classify(values):
    """Return a compatibility class under a single bit error. Erasures are known."""
    require(len(values) >= 2 and sum(x is None for x in values) <= 1, "missing return words")
    known = [x for x in values if x is not None]
    require(all(type(v) is int and 0 <= v <= 255 for v in known), "expected unsigned bytes")
    ones = sum(v.bit_count() for v in known)
    if ones <= 1:
        return "low"
    if 8 * len(known) - ones <= 1:
        return "high"
    return "switching"


def classes(lanes):
    require(
        set(lanes) == set(LANES)
        and all(type(raw) is bytes and len(raw) >= WIDTH for raw in lanes.values())
        and len(set(map(len, lanes.values()))) == 1,
        "unmatched return paths",
    )
    return {
        k: (
            "high"
            if raw.count(255) == len(raw)
            else "low"
            if raw.count(0) == len(raw)
            else "switching"
        )
        for k, raw in lanes.items()
    }


def shapes(raw):
    # Group windows only when their entire vector of per-word populations is equal.
    weights = raw.translate(POPCOUNT)
    return {weights[i : i + WIDTH] for i in range(len(weights) - WIDTH + 1)}


def margin(groups, offsets, *, stop=None):
    best = 8 * len(offsets)
    for group in groups:
        d = separated([group[j] for j in offsets])
        best = min(best, d)
        if best == 0 or (stop is not None and best < stop):
            return best
    return best


def options(width, size):
    # Minimize the last acquisition index after minimizing the number of words.
    for end in range(size - 1, width):
        for prefix in combinations(range(end), size - 1):
            yield [*prefix, end]


def solve(groups, width=WIDTH):
    require(
        2 <= width <= WIDTH and groups and all(len(p) == width and max(p) <= 8 for p in groups),
        "invalid switching windows",
    )
    offers = []
    for n in range(1, width + 1):
        rejected = []
        for offsets in options(width, n):
            if margin(groups, offsets, stop=3) >= 3:
                return dict(
                    status="minimum",
                    offsets=offsets,
                    lower=offers,
                    earlier_same_price=len(rejected),
                    clearance=margin(groups, offsets),
                )
            rejected.append(offsets)
        offers.append(dict(words=n, excluded=len(rejected), menu=digest(rejected)))
    return dict(status="unresolved", lower=offers)


def recipe(proof):
    require(proof["status"] == "minimum", "no decisive acquisition")
    return dict(
        format=FORMAT,
        armed=False,
        logical_lanes=list(LANES),
        offsets=validate_mask(proof["offsets"]),
        span_words=WIDTH,
        lost_per_lane=1,
        flips_per_lane=1,
        expected="switching",
        scope="qualify the stimulus and all eight returns independently",
    )


def screen(rows, plan):
    require(
        type(plan) is dict
        and digest(plan) == digest(recipe(dict(status="minimum", offsets=plan.get("offsets")))),
        "changed liveness contract",
    )
    indices = plan["offsets"]
    require(
        type(rows) is dict
        and set(rows) == set(indices)
        and all(
            type(k) is int and type(row) is list and len(row) == len(LANES)
            for k, row in rows.items()
        ),
        "expected one row per requested offset",
    )
    observed = {str(k): classify([rows[i][j] for i in indices]) for j, k in enumerate(LANES)}
    return dict(
        armed=False,
        returns=observed,
        plan=digest(plan),
        disposition="hold"
        if "switching" not in observed.values()
        else "activity-only"
        if set(observed.values()) == {"switching"}
        else "inspect",
    )
