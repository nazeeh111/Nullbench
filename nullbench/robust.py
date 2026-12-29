"""A tolerance certificate for the damped shunt trap, including frequency error.

Here a test must withstand every permitted measurement error and still
clear the decision guard. The proof needs twice the guard. See docs/PROOF.md.
"""

from __future__ import annotations

import itertools
from fractions import Fraction as F
from math import sqrt

from .forest import TAU, Response
from .model import Tone, load_case, number, require, voltage
from .search import analyze, cheaper_count

TOPOLOGY = {
    "R1": ("in", "out"),
    "R2": ("out", "0"),
    "R99": ("out", "0"),
    "C99": ("out", "0"),
    "L1": ("out", "n1"),
    "C1": ("n1", "n2"),
    "R3": ("n2", "0"),
}


def limits(net, tolerance):
    require(
        {n: (a, b) for n, a, b, x in net} == TOPOLOGY and set(tolerance) == set(TOPOLOGY),
        "certificate supports the Ridge topology only",
    )
    pairs = {}
    for n, _, _, x in net:
        u = F(str(number(tolerance[n], 0, 0.4)))
        pairs[n] = F(str(x)) * (1 - u), F(str(x)) * (1 + u)
    return pairs


def concrete(net, pairs, bits):
    circuit = []
    for n, a, b, x in net:
        v = pairs[n][bits[n]]
        require(F(str(float(v))) == v, "non-exact decimal component endpoint")
        circuit.append([n, a, b, float(v)])
    return circuit


def span(box, lo, hi):
    w1, w2 = TAU * lo, TAU * hi
    return w1 * box["L1"][0] - 1 / (w1 * box["C1"][0]), w2 * box["L1"][1] - 1 / (w2 * box["C1"][1])


def passive_lower(box, lo, hi):
    # The real part of 1/H is at least one. Bound its magnitude by
    # the triangle inequality for a sufficient full-box acceptance check.
    a, b = span(box, lo, hi)
    x_min = max(F(0), a, -b)
    z_lower = max(box["R3"][0], x_min)
    ad = 1 / box["R2"][0] + 1 / box["R99"][0] + TAU * hi * box["C99"][1] + 1 / z_lower
    return 1 / (1 + box["R1"][1] * ad)


def certify(data, config):
    s, ref, nets = load_case(data)
    require(config["format"] == "nullbench-ridge-box/1" and len(s.bands) == 1, "wrong proof domain")
    net = nets[config["build"]]
    eps = config["frequency_error_hz"]
    require(type(eps) is int and 0 <= eps <= 10, "invalid frequency error")
    box = limits(net, config["relative_tolerance"])
    refbox = limits(ref, config["relative_tolerance"])
    band = s.bands[0]
    gmax = max(F(str(r.guard)) for r in s.recipes)
    lower = F(str(band.minimum))
    require(1 + 2 * gmax <= F(str(band.maximum)), "upper limit cannot be screened this way")
    ctrl = passive_lower(refbox, band.lo - eps, band.hi + eps)
    require(ctrl - 2 * gmax >= lower, "reference not certified")
    base = [passive_lower(box, t.hz - eps, t.hz + eps) for t in s.legacy]
    require(min(base) - 2 * gmax >= lower, "legacy not certified")
    # An adversary is free to choose this one realization. Every universal
    # test must work here, including the possible +eps offset in frequency.
    idx = {"R1": 0, "R2": 1, "R3": 0, "L1": 1, "C1": 1, "R99": 1, "C99": 1}
    endpoint = concrete(net, box, idx)
    response = Response.from_net(endpoint)
    options = []
    excluded = {}
    for r in s.recipes:
        from dataclasses import replace

        shifted = replace(band, lo=band.lo + eps, hi=band.hi + eps)
        q, _ = response.partition(shifted, 2 * F(str(r.guard)))
        excluded[r.name] = [[a - eps, b - eps, v] for a, b, v in q]
        for a, b, v in q:
            if v == "fail":
                options.append(Tone(b - eps, r.name))
    require(options, "one allowed realization hides the fault at all settings")
    t = min(options, key=s.key)
    h = t.hz
    margin = F(str(s.recipe(t.recipe).guard))
    # Establish that this realization also maximizes gain at the chosen tone.
    # The inequalities below justify each monotonic substitution.
    xlo, x = span(box, h - eps, h + eps)
    k = TAU * (h + eps) * box["C99"][1]
    r_hi = box["R3"][1]
    b_hi = box["R1"][1]
    require(x > 0 and x >= -xlo and k * x < 1, "outside the upper-side proof domain")
    require(k * (r_hi**2 + x * x) < x, "shunt capacitance monotonicity unknown")
    require(x * x > r_hi**2 + b_hi * r_hi, "damping monotonicity unknown")
    b = box["R1"][0]
    g = 1 / box["R2"][1] + 1 / box["R99"][1]
    r = box["R3"][0]
    m = r * r + x * x
    denominator = (1 + b * (g + r / m)) ** 2 + (b * (k - x / m)) ** 2
    require(
        lower > 2 * margin and denominator * (lower - 2 * margin) ** 2 > 1,
        "worst corner inside acceptance band",
    )
    upper = sqrt(float(1 / denominator))
    require(abs(response.gain(h + eps) - upper) < 1e-11, "analytic mismatch")
    # Cross-check all 128 endpoint configurations at both frequency extremes.
    values = []
    for bits in itertools.product((0, 1), repeat=len(box)):
        candidate = concrete(net, box, dict(zip(box, bits)))
        for f in (h - eps, h + eps):
            values.append(abs(voltage(candidate, f)))
    require(abs(max(values) - upper) < 1e-10, "corner sweep disagrees with analytic proof")
    nominal = analyze({**data, "builds": {"candidate": net}})["builds"]["candidate"]["witness"]
    return {
        "format": "nullbench-box-result/1",
        "model": "damped shunt trap",
        "config": config,
        "binding_corner": endpoint,
        "nominal": nominal,
        "corner_at_nominal": response.gain(nominal["hz"]),
        "universal": {
            **s.describe(t),
            "nominal_gain": abs(voltage(net, h)),
            "upper_gain": upper,
            "max_with_error_and_guard": upper + 2 * float(margin),
            "remaining_gain_clearance": float(lower) - upper - 2 * float(margin),
            "candidate_legacy_lower": [float(v) for v in base],
            "reference_lower": float(ctrl),
            "bound_checks": len(values),
            "cheaper_excluded": cheaper_count(s, t),
        },
        "necessary_corner_ranges": excluded,
        "reactance_ohm": [float(xlo), float(x)],
        "max_shunt_siemens": float(k),
        "premium_us": s.cost(t) - nominal["cost_us"],
    }
