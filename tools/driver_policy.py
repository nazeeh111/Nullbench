"""Choose an impedance experiment without access to any additional readings."""

from __future__ import annotations

import math
from fractions import Fraction as F
from types import SimpleNamespace

from nullbench.model import require
from tools.branch_box import Clause, bounded_sign, command_spans
from tools.inverse import Link, compatible, enclose, examples, frac, integer_polys
from tools.next_probe import PathSet, challenge, envelope

DOMAIN = ((0.05, 500), (1e-6, 2), (1e-9, 1))


def settings(low, high):
    a = math.ceil(max(20, 1.10 * low))
    b = math.floor(min(640, 0.90 * high))
    require(0 < a < b, "invalid measurement band")
    return [round(a * (b / a) ** p) for p in (0, 0.40, 0.74, 1)]


def grade(obs, scale):
    x, y, coherence = map(frac, obs)
    if coherence < F(95, 100):
        return "unusable"
    q = frac(scale)
    z = x * x + y * y
    if z > (F(31, 10) * q) ** 2:
        return "fail"
    if z <= (F(29, 10) * q) ** 2:
        return "pass"
    return "uncertain"


def screen(phasors, scale):
    grades = [grade(point, scale) for point in phasors]
    return next((g for g in ("unusable", "fail", "uncertain") if g in grades), "pass")


def winding(r, le):
    return Link("series", ("motor",), *integer_polys([frac(r), frac(le)], [1], [1], [0]))


def fit(frequencies, observations):
    a, b = frequencies[-2:]
    u, v = observations[-2:]
    r = min(row[0] for row in observations)
    inductance = round(max(0.0, (b * v[1] - a * u[1]) / (math.tau * (b * b - a * a))), 10)
    return r, inductance


def decision(frequencies, observations):
    """The entire observable interface. No driver identifier or peak metadata."""
    require(len(frequencies) == len(observations) == 4, "expected exactly four points")
    require(
        frequencies == sorted(frequencies)
        and all(type(h) is int and 20 <= h <= 640 for h in frequencies),
        "invalid frequency",
    )
    require(
        all(len(row) == 3 and all(math.isfinite(x) for x in row) for row in observations),
        "invalid estimates",
    )
    report = dict(hz=None, status="blocked", sites=frequencies)
    if len(set(frequencies)) < 4:
        return report
    scale, L = fit(frequencies, observations)
    if not 0 < scale < 10000:
        return report
    report.update(scale=scale, series_h=L, installed=screen(observations, scale))
    if report["installed"] != "pass":
        return report
    link = winding(scale, L)
    rho = frac(scale) / 5
    domain = link.region(DOMAIN)
    tests = tuple(
        link.observation(h, frac(x), frac(y), rho)
        for h, (x, y, _) in zip(frequencies, observations, strict=True)
    )
    box = enclose(domain, tests)
    if box is None:
        report["status"] = "inconsistent"
        return report
    point = next(examples(box, tests, 1), None)
    if point is None:
        report["status"] = "open"
        return report
    state = PathSet(link, domain, tests, box, point)
    band = SimpleNamespace(minimum=0, maximum=3 * frac(scale))
    threshold = 3 * frac(scale) / 10
    possible = set(range(frequencies[0], frequencies[-1] + 1)) - set(frequencies)
    report.update(bounds=[round(x, 5) for x in envelope(link, box)["resonance_hz"]], cuts=[])
    first = point
    mid = False
    for i in range(25):
        if point is not None:
            require(compatible(point, tests), "unsupported price example")
            response = link.response(point)
            clauses = [
                Clause(response.q, True),
                Clause(response.above(band.maximum + threshold), True),
            ]
            intervals = command_spans(clauses, frequencies[0], frequencies[-1], 0, bounded_sign)
            report["cuts"].append(dict(example=[str(x) for x in point], intervals=intervals))
            possible = {x for x in possible if any(a <= x <= b for a, b in intervals)}
        if not possible:
            break
        cheapest = max(possible)
        if mid or i == 24:
            f = min(possible, key=lambda h: (abs(h - math.sqrt(float(first[2] / first[1]))), -h))
        else:
            f = cheapest
        result, point, _ = challenge(state, band, threshold, f, 0)
        if result == "empty":
            report.update(
                status="certified",
                hz=f,
                us=math.ceil(20e6 / f),
                lower_us=math.ceil(20e6 / cheapest),
                minimum=f == cheapest,
            )
            return report
        if mid:
            break
        if result == "open":
            mid = True
    support = report["cuts"][0]["intervals"]
    menu = [x for a, b in support for x in range(a, b + 1) if x not in frequencies]
    if menu:
        h = min(menu, key=lambda f: (abs(f - math.sqrt(float(first[2] / first[1]))), -f))
        report.update(status="exploratory", hz=h, us=math.ceil(20e6 / h))
    else:
        report.update(status="no_probe")
    return report
