"""Minimum fixed combinations of tests over a continuous branch tolerance box.

A finite set of admissible realizations forces a cost lower bound. A separate
subdivision certificate proves that the same bill works over the whole box.
"""

from __future__ import annotations

import math
from fractions import Fraction as F
from functools import lru_cache
from itertools import product

from nullbench.forest import TAU
from nullbench.model import digest, load_case, require, voltage
from tools.branch_box import (
    Errors,
    Port,
    bounded_sign,
    command_spans,
    extension,
    first_bad,
    masks,
    network_port,
)
from tools.covering import optimize, verify
from tools.hypotheses import driving_impedance
from tools.variation import as_ranges


class Box:
    def __init__(self, box):
        self.box = box

    def bounds(self, _):
        return self.box


def commands(spec, port, parts, point, radius):
    fixed = Box(tuple((v, v) for v in point))
    result = []
    check = lru_cache(3000)(bounded_sign)
    for b in spec.bands:
        for r in spec.recipes:
            form = masks(port, parts, fixed, b, r)
            for side, assertions in form["failures"].items():
                for a, z in command_spans(form["control"] + assertions, b.lo, b.hi, radius, check):
                    result.append(dict(lo=a, hi=z, recipe=r.name, side=side))
    return result


def midpoint(values):
    return sum(values) / 2


def seeds(box):
    return sorted(set(product(*box)) | {tuple(map(midpoint, box))})


def roots(a, b, c):
    if a == 0:
        return [-c / b] if b else []
    d = b * b - 4 * a * c
    if d < 0:
        return []
    r = -0.5 * (b + math.copysign(math.sqrt(d), b))
    return [r / a, c / r] if r else [0.0]


def sample_edges(spec, ref, parts, box, probes, radius):
    """Suggest new support points with complex voltages along four edges.

    Floating point is used for proposals only. Each proposed realization must
    subsequently fail to be covered under the independent rational calculation.
    """
    dest = int(parts[2][2] == "in")
    values = []
    for t in probes:
        h = t["hz"]
        b = spec.band(h)
        u = 2 * spec.recipe(t["recipe"]).guard
        for delta in sorted({-radius, 0, radius}):
            f = h + delta
            values.append(
                (
                    h,
                    math.tau * f,
                    voltage(ref, f),
                    driving_impedance(ref, f),
                    b.minimum - u,
                    b.maximum + u,
                )
            )
    R, L, C = box
    S = (1 / C[1], 1 / C[0])
    out = set()
    for fixed_l, fixed_v in product((False, True), (0, 1)):
        fixed = (L if fixed_l else S)[fixed_v]
        limits = S if fixed_l else L
        for r in R:
            corners = {0.0, 1.0}
            local = []
            for h, w, m, z, low, high in values:
                # f is fixed. Reactance is affine in L and 1/C. Solve for
                # each threshold along the current edge.
                if fixed_l:
                    x0 = w * float(fixed) - float(limits[0]) / w
                    dx = -float(limits[1] - limits[0]) / w
                else:
                    x0 = w * float(limits[0]) - float(fixed) / w
                    dx = w * float(limits[1] - limits[0])
                if dx == 0:
                    continue
                a = m * float(r) + dest * z
                b = float(r) + z
                for threshold in (low, high):
                    if threshold <= 0:
                        continue
                    t2 = threshold**2
                    A = abs(m) ** 2 - t2
                    B = 2 * ((m * 1j * a.conjugate()).real - t2 * b.imag)
                    D = abs(a) ** 2 - t2 * abs(b) ** 2
                    for x in roots(A, B, D):
                        pos = (x - x0) / dx
                        if 0 < pos < 1:
                            corners.add(pos)
                local.append((h, (m * 1j * dx, a + 1j * x0 * m, 1j * dx, b + 1j * x0, low, high)))

            def caught(p):
                cases = {}
                for h, (a, b, c, d, low, high) in local:
                    value = abs((a * p + b) / (c * p + d))
                    cases.setdefault(h, []).append(-1 if value < low else 1 if value > high else 0)
                # Treat the fixed list of endpoints as optimistic. An
                # interior source offset can later rule out another probe.
                return any(
                    all(v == 1 for v in states) or all(v == -1 for v in states)
                    for states in cases.values()
                )

            holes = []
            order = sorted(corners)
            for a, b in zip(order, order[1:]):
                if b - a < 1e-10 or caught((a + b) / 2):
                    continue
                if holes and holes[-1][1] == a:
                    holes[-1][1] = b
                else:
                    holes.append([a, b])
            for a, b in holes:
                width = min(1e-7, (b - a) / 6)
                for pos in (a + width, b - width):
                    y = limits[0] + (limits[1] - limits[0]) * F(round(pos * 10**10), 10**10)
                    l, v = (fixed, y) if fixed_l else (y, fixed)
                    out.add((r, l, 1 / v))
    return sorted(out)


def clip(poly, k, direction):
    """Retain one closed side of v=k L, with v=1/C. Coordinates are exact."""
    result = []
    for p, q in zip(poly, poly[1:] + poly[:1]):
        a = direction * (p[1] - k * p[0])
        b = direction * (q[1] - k * q[0])
        if a >= 0:
            result.append(p)
        if a * b < 0:
            result.append(tuple((x * b - z * a) / (b - a) for x, z in zip(p, q)))
    return list(dict.fromkeys(result))


def envelope(poly, R, h, radius):
    """Enclose X=y L-1/C for every point using the two endpoint chords.

    The minimum over a polygon is concave in y. The maximum is convex.
    Both chord errors therefore point outward, including between endpoints.
    """
    a, b = tuple((TAU * (h + v)) ** 2 for v in (-radius, radius))

    def edge(fn):
        if a == b:
            l, v = fn(poly, key=lambda p: a * p[0] - p[1])
            return l, 1 / v
        x = fn(a * l - v for l, v in poly)
        z = fn(b * l - v for l, v in poly)
        slope = (z - x) / (b - a)
        return slope, 1 / (a * slope - x)

    l, c = zip(edge(min), edge(max))
    return Box((R, l, c))


def tile(spec, port, parts, box, tests, radius, tree=None):
    """Split the full polygon into closed regions, each refuted by one tone."""
    R, L, C = box
    rectangle = [(L[i], 1 / C[j]) for i, j in ((0, 1), (1, 1), (1, 0), (0, 0))]
    checker = lru_cache(42000)(bounded_sign)

    def prove(poly, idx):
        t = tests[idx]
        h = t["hz"]
        band = spec.band(h)
        require(band.lo <= h - radius <= h + radius <= band.hi, "illegal window")
        region = envelope(poly, R, h, radius)
        conditions = masks(port, parts, region, band, spec.recipe(t["recipe"]))
        for side, mask in conditions["failures"].items():
            if first_bad(conditions["control"] + mask, h - radius, h + radius, checker) is None:
                return side
        return None

    start = min(v / l for l, v in rectangle)
    end = max(v / l for l, v in rectangle)
    count = 0

    def walk(poly, low, high, node, depth=0):
        nonlocal count
        count += 1
        require(poly and depth <= 36 and count <= 4000, "could not certify resonance subregion")
        mid = (low + high) / 2
        if node is None:
            center = math.sqrt(float(mid)) / math.tau
            order = sorted(range(len(tests)), key=lambda i: abs(tests[i]["hz"] - center))
        else:
            require(type(node) is list and len(node) == 2, "malformed tree")
            leaf = type(node[0]) is int
            require(not leaf or 0 <= node[0] < len(tests), "invalid probe")
            order = [node[0]] if leaf else []
        for idx in order:
            side = prove(poly, idx)
            if side:
                require(node is None or node == [idx, side], "changed proof direction")
                return [idx, side]
        require(node is None or not order, "unproved leaf")
        require(low < high, "zero-width split")
        return [
            walk(clip(poly, mid, direction), a, b, (node[i] if node else None), depth + 1)
            for i, (direction, a, b) in enumerate(((-1, low, mid), (1, mid, high)))
        ]

    result = walk(rectangle, start, end, tree)
    return result, (count + 1) // 2


def plan(data, key, prior, errors=Errors(), audit=None, verbose=False):
    from tools.branch_box import assess

    spec, ref, nets = load_case(data)
    port = Port(network_port(ref))
    parts = extension(ref, nets[key])
    box = errors.bounds(parts)
    radius = errors.source_hz
    record = assess(data, key, prior, errors, port)
    points = {}
    rows = {}

    def include(point, existing=()):
        require(
            all(a <= x <= b for x, (a, b) in zip(point, box, strict=True)),
            "realization outside box",
        )
        identity = [str(v) for v in point]
        token = "p" + digest(identity)[:12]
        if token in points:
            require(points[token]["values"] == identity, "support collision")
            return False
        menu = commands(spec, port, parts, point, radius)
        if any(
            q["lo"] <= t["hz"] <= q["hi"] and q["recipe"] == t["recipe"]
            for t in existing
            for q in menu
        ):
            return False
        points[token] = dict(values=identity, intervals=menu)
        rows[token] = as_ranges(spec, menu)
        return True

    base = dict(
        format="nullbench-continuous-cover/1",
        case_id=digest(data),
        alternative=key,
        prior_id=digest(prior),
        single=record,
        errors=dict(vars(errors)),
    )
    if audit is None:
        for point in seeds(box):
            include(point)
    else:
        for item in audit["support"].values():
            require(include(tuple(F(x) for x in item["values"])), "repeated support point")
        require(audit["support"] == points, "changed support or menu")
    for iteration in range(30):
        impossible = next((k for k in sorted(points) if not points[k]["intervals"]), None)
        if impossible:
            result = dict(**base, status="infeasible", support=points, obstruction=impossible)
            require(audit is None or audit == result, "changed obstruction")
            return result
        proof = optimize(spec, rows, points) if audit is None else audit["lower"]
        verify(data["spec"], rows, points, proof)
        probes = proof["tests"]
        if verbose:
            print(
                spec.name, len(points), [t["hz"] for t in probes], proof["minimum_us"], flush=True
            )
        if audit is None:
            more = sample_edges(spec, ref, parts, box, probes, radius)
            if sum(include(point, probes) for point in more):
                continue
        result, leaves = tile(
            spec, port, parts, box, probes, radius, audit["proof"] if audit is not None else None
        )
        output = dict(
            **base,
            status="guaranteed" if record["guaranteed_prior"] else "conditional",
            support=points,
            lower=proof,
            proof=result,
            regions=leaves,
        )
        require(audit is None or audit == output, "incorrect continuum certificate")
        return output
    raise ValueError("counterexample search budget exhausted")
