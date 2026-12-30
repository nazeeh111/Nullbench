"""Choose one informative new measurement with no reliance on the fit for grading."""

from __future__ import annotations

import math

from nullbench.model import require, solve
from tools.load_plan import ROLES, diagnostic
from tools.load_seek import validate_domain


def fit(points, degree, base):
    """Real-coefficient rational approximation with constrained DC numerator.

    A sum of two parallel RLC impedances has a degree-four denominator,
    zero DC and zero infinite-frequency limit. Only proposals use this fit.
    """
    rows = []
    rhs = []
    for h, z, noise in points:
        t = 1j * h / base
        a = [t**i for i in range(1, degree)] + [-z * t**i for i in range(1, degree + 1)]
        w = 1 / max(noise, 1e-4)
        for part in ("real", "imag"):
            rows.append([w * getattr(v, part) for v in a])
            rhs.append(w * getattr(z, part))

    def dot(a, b):
        return math.fsum(u * v for u, v in zip(a, b))

    columns = list(zip(*rows))
    scaling = [math.sqrt(dot(col, col)) + 1e-12 for col in columns]
    normalized = [[v / s for v in col] for s, col in zip(scaling, columns)]
    mat = [
        [dot(c, d) + 1e-13 * (i == j) for j, d in enumerate(normalized)]
        for i, c in enumerate(normalized)
    ]
    x = solve(mat, [dot(c, rhs) for c in normalized])
    coeff = [v / s for v, s in zip(x, scaling)]

    def predict(h):
        t = 1j * h / base
        p = sum(v * t**k for k, v in enumerate(coeff[: degree - 1], 1))
        q = 1 + sum(v * t**k for k, v in enumerate(coeff[degree - 1 :], 1))
        return p / q if abs(q) > 1e-15 else 0j

    return predict


def suggest(case, domain):
    """Return one unevaluated tone. Never issue a pass or rejection based on a fit."""
    validate_domain(domain)
    a, b = domain["low_hz"], domain["high_hz"]
    old = case.spec["hz"]
    require(all(a <= h <= b for h in old), "pilot out of range")
    if any(v["decision"] != "pass" for v in case.legacy()):
        return None
    points = []
    scale = domain["control_cap_ohm"]
    for h in old:
        if any(diagnostic(case, h, r)["status"] != "compatible" for r in ROLES):
            return None
        (c, u), (z, w) = [case.triple(h, r).ball for r in ROLES]
        points.append((h, complex(z - c) / scale, float(u + w) / scale))
    if len(points) < 2:
        return None

    def crossing():
        # Positive to negative reactance brackets a passive impedance peak
        # in a single isolated mode. For any other circuit it is only a hint.
        proposals = []
        for (l, u, x), (r, v, y) in zip(points, points[1:]):
            if u.imag <= 0 or v.imag >= 0 or r - l < 2:
                continue
            h = round(math.sqrt(l * r))
            merit = (u.imag - v.imag) / max(x + y, 0.001)
            if l < h < r:
                proposals.append((round(merit, 6), h))
        if not proposals:
            return None
        return dict(hz=max(proposals)[1], fit_order=0, purpose="measure-four-states")

    if max(abs(z) / max(r, 1e-12) for h, z, r in points) < 0.2:
        return crossing()
    middle = math.sqrt(a * b)
    candidates = []
    for degree in (2, 4):
        if len(points) < degree:
            continue
        try:
            predict = fit(points, degree, middle)
        except ValueError:
            continue
        # Credibility only affects the next measurement. Reject a fit with
        # conspicuously negative resistance or large pilot discrepancies.
        residual = max(abs(z - predict(h)) / max(r, 1e-4) for h, z, r in points)
        if residual > 3:
            continue
        if min(predict(a + (b - a) * j / 48).real for j in range(49)) < -0.04:
            continue
        penalty = (degree - 2) * 0.22
        candidates.append((round(residual, 6) + penalty, degree, predict))
    if not candidates:
        return crossing()
    _, degree, estimate = min(candidates)

    def score(h):
        z = estimate(h)
        return round(min(1e5, z.real), 7), h

    best = max((score(h) for h in range(a, b + 1) if h not in old), default=None)
    if best is None or best[0] <= 0:
        return crossing()
    return dict(hz=best[1], fit_order=degree, purpose="measure-four-states")
