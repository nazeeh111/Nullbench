"""One-port load synthesis for a reference with no supplied alternative designs.

A proposal adds three ideal, passive elements without modifying a single
existing component or wire. Re-evaluate promoted networks by nodal analysis.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from functools import lru_cache

from nullbench.model import Tone, circuit, decision, digest, require, solve, voltage

GRAMMAR = {
    "format": "nullbench-passive-branches/1",
    "ends": ["0", "in"],
    "resistance_ohm": [10, 22, 47, 100, 220, 470, 1000],
    "inductance_uh": [470, 1000, 2200, 4700, 10000, 22000, 47000, 100000],
    "capacitance_pf": [
        1000,
        1500,
        2200,
        3300,
        4700,
        6800,
        10000,
        15000,
        22000,
        33000,
        47000,
        68000,
        100000,
        150000,
        220000,
        330000,
        470000,
    ],
    "maximum_q": 60,
}


def driving_impedance(ref, hz):
    """Clamp the input to AC ground. Inject one ampere in the linear model."""
    nodes = sorted({x for _, a, b, _ in ref for x in (a, b)} - {"0", "in"})
    index = {n: i for i, n in enumerate(nodes)}
    matrix = [[0j] * len(nodes) for _ in nodes]
    rhs = [complex(n == "out") for n in nodes]
    w = 1j * math.tau * hz
    for part, a, b, val in ref:
        y = {"R": 1 / val, "C": w * val, "L": 1 / (w * val)}[part[0]]
        for u, v in ((a, b), (b, a)):
            if u in index:
                row = matrix[index[u]]
                row[index[u]] += y
                if v in index:
                    row[index[v]] -= y
    return solve(matrix, rhs)[index["out"]]


def parts(ref, r, l, c, other):
    existing = {name for name, *_ in ref}
    taken = {n for _, a, b, _ in ref for n in [a, b]}
    require(
        len(ref) <= 15 and len(taken) <= 10, "leave room for three branches and two internal nodes"
    )

    def name(p):
        return next(p + str(i) for i in range(1, 21) if p + str(i) not in existing)

    nodes = [x for x in ("aux" + str(i) for i in range(12)) if x not in taken]
    return [
        [name("R"), "out", nodes[0], r],
        [name("L"), nodes[0], nodes[1], l],
        [name("C"), nodes[1], other, c],
    ]


def branches():
    g = GRAMMAR
    for dest, r, l, c in itertools.product(
        g["ends"], g["resistance_ohm"], g["inductance_uh"], g["capacitance_pf"]
    ):
        yield dest, r, l / 1e6, c / 1e12


def test_margin(band, g):
    return min(g - band.minimum if band.minimum else math.inf, band.maximum - g)


def propose(spec, ref, installed):
    circuit(ref)
    parts(ref, 10, 0.001, 1e-8, "0")
    prior = tuple(Tone(**t) for t in [*installed["legacy"], *installed["added"]])
    fine = min(spec.recipes, key=lambda r: (r.guard, r.name))

    @lru_cache(None)
    def port(h):
        return voltage(ref, h), driving_impedance(ref, h)

    counts = Counter()
    best = winner = None
    for destination, resistance, inductance, capacitance in branches():
        center = 1 / (math.tau * math.sqrt(inductance * capacitance))
        quality = math.sqrt(inductance / capacitance) / resistance
        target = round(center)
        b = next((v for v in spec.bands if v.lo < target < v.hi), None)
        if b is None or quality > GRAMMAR["maximum_q"]:
            counts["outside_search"] += 1
            continue

        def predict(h):
            ratio, z = port(h)
            load = resistance + 1j * (math.tau * h * inductance - 1 / (math.tau * h * capacitance))
            return ratio + (float(destination == "in") - ratio) * z / (z + load)

        left = []
        for t in prior:
            margin = test_margin(spec.band(t.hz), abs(predict(t.hz))) - spec.recipe(t.recipe).guard
            if margin <= 1e-10:
                break
            left.append(margin)
        if len(left) != len(prior):
            counts["caught_or_ambiguous"] += 1
            continue
        # Screening at three points helps avoid fragile candidates. The
        # certified interval and test prices are computed by the compiler.
        values = [abs(predict(h)) for h in range(target - 1, target + 2)]
        gap = max(b.minimum - max(values), min(values) - b.maximum) - 2 * fine.guard
        if gap <= 1e-10:
            counts["insufficient_separation"] += 1
            continue
        counts["qualifying"] += 1
        rank = (round(min(gap, min(left)), 11), round(gap, 11), -round(quality, 9), -target)
        if best is None or rank > best:
            extra = parts(ref, resistance, inductance, capacitance, destination)
            net = circuit([*ref, *extra])
            difference = max(
                abs(predict(h) - voltage(net, h))
                for h in {t.hz for t in prior} | {target - 1, target, target + 1}
            )
            require(difference < 1e-8, "one-port prediction failed")
            require(
                all(
                    decision(spec.band(t.hz), abs(voltage(net, t.hz)), spec.recipe(t.recipe).guard)
                    == "pass"
                    for t in prior
                ),
                "original did not pass",
            )
            best = rank
            winner = dict(
                id="d" + digest(net)[:12],
                parts=extra,
                attachment="shunt" if destination == "0" else "bridge",
                center_hz=round(center, 6),
                quality=round(quality, 6),
                forecast_hz=target,
                smallest_old_clearance=round(min(left), 10),
                clearance_at_three_samples=round(gap, 10),
            )
    return dict(
        choices=sum(counts.values()),
        counts=dict(counts),
        port_frequencies=port.cache_info().misses,
        proposal=winner,
    )
