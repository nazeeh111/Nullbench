"""Challenge a three-point fit with an independent fourth reading.

The same quadratic identity works for a change of load and for a one-port
calibration. A full fit is certified by exhibiting compatible phasors.
An inconsistency is certified by bounding *all* disk perturbations.
"""

from __future__ import annotations

import itertools
from fractions import Fraction as Q

from nullbench.model import require
from tools.load_geometry import C, impedance, predict


def pairs(a, b):
    """Coefficients of a(y3-y2)(y1-y0) - b(y3-y0)(y1-y2)."""
    return ((0, 1, b), (0, 2, a - b), (0, 3, -a), (1, 2, -a), (1, 3, a - b), (2, 3, b))


def relation(a, b, y):
    o, v, w, d = y
    return a * (d - w) * (v - o) - b * (d - o) * (v - w)


def project(a, b, y):
    o, v, w = y
    return (a * w * (v - o) - b * o * (v - w)) / (a * (v - o) - b * (v - w))


def gradient(a, b, y):
    o, v, w, d = y
    return (
        b * (v - w) - a * (d - w),
        a * (d - w) - b * (d - o),
        b * (d - o) - a * (v - o),
        a * (v - o) - b * (v - w),
    )


def expansion(a, b, y, u):
    f = relation(a, b, y)
    first = sum(g.bound() * r for g, r in zip(gradient(a, b, y), u))
    second = sum(k.bound() * u[i] * u[j] for i, j, k in pairs(a, b))
    return f, first + second


def snap(z, scale=10**18):
    return C(Q(round(z.x * scale), scale), Q(round(z.y * scale), scale))


def compatible(a, b, y, u):
    """Try an exact one-coordinate correction, then distribute the error.

    Every success is checked by direct substitution. This routine need not
    find every feasible point. A miss alone never implies inconsistency.
    """
    f = relation(a, b, y)
    if f == C(0):
        return y
    g = gradient(a, b, y)
    reach = [r * h.bound() for r, h in zip(u, g)]
    total = sum(reach)
    if not total:
        return None
    for distribute in (False, True):
        if distribute and f.sq() > (total * 2) ** 2:
            continue
        t = list(y)
        if distribute:
            for i, h in enumerate(g):
                if h.sq():
                    t[i] += snap(-f * reach[i] / total / h)
        for j in sorted(range(4), key=reach.__getitem__, reverse=True):
            v = list(t)
            slope = gradient(a, b, v)[j]
            if slope.sq():
                v[j] -= relation(a, b, v) / slope
                if all((w - z).sq() <= r * r for w, z, r in zip(v, y, u)):
                    require(relation(a, b, v) == C(0), "invalid correction")
                    return tuple(v)
    return None


def challenge(triple, load, reading):
    """Validate a triple independently, without tightening the pre-check price model."""
    require(not triple.reason, triple.reason)
    a, b = triple.a, triple.b
    y = (*triple.m, reading.value)
    u = (*triple.u, reading.radius)
    nominal = a.ohm, b.ohm, load.ohm
    # Cross multiplication cancels the three nominal resistor denominators.
    # At (a,b,c), the two projective coefficients are (b-a,b-c).
    f, reach = expansion(C(b.ohm - a.ohm), C(b.ohm - load.ohm), y, u)
    for left, right, r in ((-1, 0, a.error), (1, 1, b.error), (0, -1, load.error)):
        e, w = expansion(C(left), C(right), y, u)
        reach += (e.bound() + w) * r
    z, _ = triple.ball
    expected = predict(a.ohm, triple.m, z, load.ohm)
    details = dict(predicted=expected.pair(), distance=float((reading.value - expected).bound()))
    if f.sq() > reach**2:
        return dict(status="incompatible", **details)
    # A specific successful setting suffices, even with resistor tolerance.
    for ca, cb, cc in itertools.chain(
        [nominal], itertools.product((a.low, a.high), (b.low, b.high), (load.low, load.high))
    ):
        witness = compatible(C(cb - ca), C(cb - cc), y, u)
        if witness:
            z = impedance(ca, cb, witness[:3])
            require(
                z.x > 0 and predict(ca, witness, z, cc) == witness[3], "invalid holdout prediction"
            )
            return dict(status="compatible", **details)
    return dict(status="unresolved", **details)
