"""Find a previously untested frequency from changes in measured output impedance.

A conditional search for a passive parallel RLC in series with an unknown
reference. Computation is exact over an explicitly enlarged uncertainty set.
No schematic, injected element, desired resonance or sweep samples enter seek.
"""

from __future__ import annotations

from fractions import Fraction as Q
from math import ceil, floor, isqrt

from nullbench.model import digest, require
from tools.load_geometry import Load
from tools.load_plan import (
    ROLES,
    diagnostic,
    fields,
    integer,
    order,
    target,
    timing,
    validate,
)

SCALE = 10**18
FORMAT = "nullbench-load-seek/1"


def validate_domain(d):
    fields(d, "format low_hz high_hz control_cap_ohm min_parallel_ohm max_parallel_ohm")
    require(d["format"] == FORMAT, "unknown domain")
    integer(d["low_hz"], 100, 99999)
    integer(d["high_hz"], d["low_hz"] + 1, 100000)
    integer(d["control_cap_ohm"], 1, 10**7)
    integer(d["min_parallel_ohm"], 1, 10**7)
    integer(d["max_parallel_ohm"], d["min_parallel_ohm"], 10**8)


def clip(poly, signed):
    """Retain points in a closed half-plane. Include line and point degeneracies."""
    if not poly:
        return []
    out = []
    last = poly[-1]
    a = signed(*last)
    for point in poly:
        b = signed(*point)
        if (a < 0) != (b < 0):
            out.append(tuple((x * b - y * a) / (b - a) for x, y in zip(last, point)))
        if b >= 0:
            out.append(point)
        last = point
        a = b
    return list(dict.fromkeys(out))


def project(case, h, cap):
    """Invert a complex disk on the impedance difference, then round a box outward."""
    (c, u), (d, v) = [case.triple(h, k).ball for k in ROLES]
    if c.sq() > (cap + u) ** 2:
        return dict(hz=h, status="control-cap")
    z = d - c
    radius = u + v
    den = z.sq() - radius**2
    if den <= 0:
        return dict(hz=h, status="weak")
    center = z.conj() / den
    err = radius / den

    def bracket(x):
        return [floor((x - err) * SCALE), ceil((x + err) * SCALE)]

    return dict(hz=h, status="used", real=bracket(center.x), imag=bracket(center.y))


def polygon(boxes, domain):
    # W = 1 / (Zd - Zc) = g + i (p h - q / h) in siemens.
    # p = 2 pi C, q = 1/(2 pi L). Keep correlated p and q in one polygon.
    lo = Q(1, domain["max_parallel_ohm"])
    hi = Q(1, domain["min_parallel_ohm"])
    small, big = Q(1, 10**14), Q(1)
    low, high = Q(1, 10**8), Q(10**10)
    shape = [(small, low), (big, low), (big, high), (small, high)]
    for row in boxes:
        if row["status"] != "used":
            continue
        h = row["hz"]
        lo = max(lo, Q(row["real"][0], SCALE))
        hi = min(hi, Q(row["real"][1], SCALE))
        a, b = [Q(t, SCALE) for t in row["imag"]]
        shape = clip(shape, lambda p, q: p * h - q / h - a)
        shape = clip(shape, lambda p, q: b - p * h + q / h)
    return (lo, hi), shape


def worst_den_sq(r, cap, g, t):
    """Smallest |r+Zc+1/(g+i*t)|^2 for Re Zc >= 0 and |Zc|<=cap."""
    d = g * g + t * t
    imag = max(Q(0), abs(t) / d - cap)
    return (r + g / d) ** 2 + imag * imag


def corridor(spec, domain, gs, shape, recipe, m):
    """All integer frequencies certified by the enlarged model for this capture."""
    cap = domain["control_cap_ohm"]
    load = Load(m["ohm"], spec["ppm"])
    a, b = domain["low_hz"], domain["high_hz"]
    if load.low <= target(spec, recipe, "control") * (load.low + cap):
        return dict(status="control", band=None)
    r = load.high
    limit = r / target(spec, recipe, "dut")
    # The control check implies strict concavity after clearing |W|^2,
    # even at the weakest load. See docs/LOAD-METHOD.md.
    require(r + cap < limit, "invalid separation margin")

    def passes(t):
        return all(worst_den_sq(r, cap, g, t) > limit * limit for g in gs)

    if not passes(Q(0)):
        return dict(status="peak", band=None)

    def left(h):
        return passes(min(Q(0), min(p * h - q / h for p, q in shape)))

    def right(h):
        return passes(max(Q(0), max(p * h - q / h for p, q in shape)))

    lo, hi = a - 1, b + 1
    while hi - lo > 1:
        h = (lo + hi) // 2
        if left(h):
            hi = h
        else:
            lo = h
    first = hi
    lo, hi = a - 1, b + 1
    while hi - lo > 1:
        h = (lo + hi) // 2
        if right(h):
            lo = h
        else:
            hi = h
    last = lo
    if first > last:
        return dict(status="no-overlap", band=None)
    require(
        left(first)
        and right(last)
        and (first == a or not left(first - 1))
        and (last == b or not right(last + 1)),
        "nonmaximal interval",
    )
    h = last
    while h >= first and h in spec["hz"]:
        h -= 1
    band = [first, last]
    if h < first:
        return dict(status="already-tested", band=band)
    return dict(status="certified", band=band, hz=h, **timing(spec, h, recipe, m))


def center_interval(shape):
    points = [b / a for a, b in shape]
    upper = max(points)
    a = isqrt(floor(min(points)))
    b = isqrt(floor(upper))
    return [a, b + (b * b < upper)]


def seek(case, domain):
    spec = validate(case.spec)
    validate_domain(domain)
    start, end = domain["low_hz"], domain["high_hz"]
    require(all(start <= h <= end for h in spec["hz"]), "pilot outside search band")
    result = dict(
        format="nullbench-load-forecast/1",
        case=case.identity(),
        domain=digest(domain),
        boxes=[],
        offers=[],
        action=None,
    )
    if any(r["decision"] != "pass" for r in case.legacy()):
        return dict(**result, status="legacy-hold")
    if any(diagnostic(case, h, k)["status"] != "compatible" for h in spec["hz"] for k in ROLES):
        return dict(**result, status="fixture-hold")
    rows = result["boxes"] = [project(case, h, domain["control_cap_ohm"]) for h in spec["hz"]]
    gs, shape = polygon(rows, domain)
    if any(r["status"] == "control-cap" for r in rows) or not shape or gs[0] > gs[1]:
        return dict(**result, status="model-conflict")
    if sum(v["status"] == "used" for v in rows) < 2:
        return dict(**result, status="weak-pilots")
    result["outer"] = dict(
        g=[str(x) for x in gs],
        pq=[[str(a), str(b)] for a, b in shape],
        resonance_hz=center_interval(shape),
    )
    for m in spec["menu"]:
        for recipe in spec["recipes"]:
            row = corridor(spec, domain, gs, shape, recipe, m)
            result["offers"].append(dict(recipe=recipe["id"], ohm=m["ohm"], **row))
    offers = [r for r in result["offers"] if r["status"] == "certified"]
    result["settings"] = (
        (end - start + 1 - len(spec["hz"])) * len(spec["menu"]) * len(spec["recipes"])
    )
    result["certified"] = sum(
        b - a + 1 - sum(a <= h <= b for h in spec["hz"]) for a, b in [r["band"] for r in offers]
    )
    if not offers:
        return dict(**result, status="no-corridor")
    result["action"] = {
        k: v for k, v in min(offers, key=order).items() if k in ("ohm", "recipe", "hz", "cost_us")
    }
    return dict(**result, status="conditional")
