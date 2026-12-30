"""A measurement-conditioned minimax test for an unknown resonant path.

Only a failed reading is physical evidence. Necessary conditions from compatible
circuits price the entire menu. Sufficient conditions use outward rounding and
inclusive subregions. A lower/upper gap or uncertainty survives in the output.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache

from nullbench.forest import TAU, Response, magnitude, primitive
from nullbench.model import (
    Spec,
    Tone,
    circuit,
    decision,
    digest,
    number,
    require,
    voltage,
)
from nullbench.search import binding
from tools.branch_box import (
    Clause,
    add,
    bounded_sign,
    command_spans,
    cross,
    multiply,
    scale,
)
from tools.inverse import (
    Constraint,
    Link,
    Region,
    compare_forms,
    compatible,
    enclose,
    examples,
    frac,
    integer_polys,
    links,
    norm,
    reactance,
    span,
)

# Broad continuous ranges. Quantities are positive SI values, i.e. ohms, H and F.
DEFAULT = {"r": [1, 10000], "l": [0.00001, 1], "c": [1e-10, 0.0001]}
LIMITS = {"r": (0.001, 1e10), "l": (1e-12, 1000), "c": (1e-15, 1)}
VERSION = "nullbench-inverse/1"


@dataclass(frozen=True)
class PathSet:
    link: Link
    domain: Region
    tests: tuple
    box: Region
    example: tuple | None


def context(data):
    require(
        isinstance(data, dict)
        and set(data)
        == {"format", "spec", "reference", "domain", "mode", "source_hz", "prior", "readings"}
        and data["format"] == VERSION,
        "invalid trace fields",
    )
    mode = data["mode"]
    require(mode in ("link", "series", "either"), "expected link, series or either")
    s = Spec.parse(data["spec"])
    ref = circuit(data["reference"])
    prior = data["prior"]
    require(
        type(prior) is dict
        and prior.keys() == {"format", "binding", "legacy", "added"}
        and prior["format"] == "nullbench-suite/1"
        and prior["binding"] == binding(s, ref)
        and prior["legacy"] == [t.to_dict() for t in s.legacy]
        and type(prior["added"]) is list,
        "installed suite does not match reference",
    )
    installed = (*s.legacy, *(Tone(**t) for t in prior["added"]))
    require(len(set(installed)) == len(installed) <= 64, "repeated or oversized suite")
    radius = data["source_hz"]
    require(
        type(radius) is int and 0 <= radius <= 25,
        "use a whole future source error bound from 0 to 25 Hz",
    )
    raw = data["domain"]
    require(type(raw) is dict and raw.keys() == LIMITS.keys(), "expected r, l and c ranges")
    ranges = []
    for k, limits in LIMITS.items():
        pair = raw[k]
        require(type(pair) is list and len(pair) == 2, "use lower and upper bounds")
        bounds = tuple(frac(number(t, *limits)) for t in pair)
        require(bounds[0] <= bounds[1], "backwards component range")
        ranges.append(bounds)
    logs = data["readings"]
    require(
        type(logs) is list and len(installed) <= len(logs) <= 80,
        "supply every installed reading first, at most 80 rows",
    )
    seen = set()
    measurements = []
    for i, v in enumerate(logs):
        require(
            type(v) is dict and set(v) == {"hz", "recipe", "real", "imag", "radius"},
            "invalid phasor row",
        )
        t = Tone(v["hz"], v["recipe"])
        s.cost(t)
        require(t not in seen, "repeated measurement")
        require(i >= len(installed) or t == installed[i], "original checks missing or out of order")
        seen.add(t)
        x = number(v["real"], -100, 100)
        y = number(v["imag"], -100, 100)
        u = number(v["radius"], 1e-12, 0.2)
        guard = max(s.recipe(t.recipe).guard, u)
        b = s.band(t.hz)
        status = grade(b, frac(x), frac(y), frac(guard))
        measurements.append((t, frac(x), frac(y), frac(u), status))
    return s, ref, installed, measurements, tuple(ranges)


def grade(b, x, y, g):
    z = x * x + y * y
    m, M = frac(b.minimum), frac(b.maximum)
    if z > (M + g) ** 2 or (m > g and z < (m - g) ** 2):
        return "fail"
    if M >= g and z <= (M - g) ** 2 and (not m or z >= (m + g) ** 2):
        return "pass"
    return "uncertain"


def infer(s, ref, readings, domain, mode):
    states = []
    discarded = []
    reference = None
    for link in links(ref, mode):
        box = link.region(domain)
        if reference is None:
            tests = tuple(link.observation(t.hz, x, y, u) for t, x, y, u, _ in readings)
            reference = all(q.a <= 0 for q in tests)
            ordering = sorted(range(len(tests)), key=lambda i: tests[i].a <= 0)
            ordered = [readings[i] for i in ordering]
            tests = tuple(tests[i] for i in ordering)
            outer = enclose(box, tests)
        else:
            outer = box
            required = []
            for t, x, y, u, _ in ordered:
                test = link.observation(t.hz, x, y, u)
                required.append(test)
                outer = test.project(outer)
                if outer is None:
                    break
            tests = tuple(required)
            if outer is not None:
                require(reference == all(q.a <= 0 for q in tests), "inconsistent control")
                outer = enclose(outer, tests, 3)
        if outer is None:
            discarded.append(link.name)
            continue
        point = None if reference else next(examples(outer, tests, 1), None)
        states.append(PathSet(link, box, tests, outer, point))
    return states, discarded, reference


def intersect(one, two):
    out = []
    for l, h in one:
        for a, b in two:
            if l <= b and a <= h:
                out.append((max(l, a), min(h, b)))
    return sorted(out)


def meet(a, b):
    return {key: intersect(a[key], b[key]) for key in a}


def has(menu, tone):
    return any(l <= tone.hz <= h for l, h in menu[tone.recipe])


def bounds_menu(s, r, d, passing=False, valid=None):
    """Each interval covers EVERY command in it. Source error varies continuously."""
    cached = lru_cache(maxsize=8192)(bounded_sign)
    answer = {}
    for recipe in s.recipes:
        margin = 2 * frac(recipe.guard)
        rows = []
        for band in s.bands:
            m, M = frac(band.minimum), frac(band.maximum)
            regular = Clause(r.q, True)
            if passing:
                if M < margin:
                    continue
                wanted = [regular, Clause(scale(r.above(M - margin), -1), False)]
                if m:
                    wanted.append(Clause(r.above(m + margin), False))
                groups = [tuple(wanted)]
            else:
                groups = [(regular, Clause(r.above(M + margin), True))]
                if m > margin:
                    groups.append((regular, Clause(scale(r.above(m - margin), -1), True)))
            parts = [(band.lo + d, band.hi - d)]
            if valid is not None:
                parts = intersect(parts, valid[recipe.name])
            for lo, hi in parts:
                if hi < lo:
                    continue
                for clauses in groups:
                    rows.extend(command_spans(clauses, lo - d, hi + d, d, cached))
        answer[recipe.name] = sorted(tuple(t) for t in rows)
    return answer


def choose(s, menu, exclude=(), skip=0):
    """Cost never increases as integer h increases within one recipe."""
    omitted = set(exclude)
    candidates = []
    for recipe, rows in menu.items():
        for lo, hi in rows:
            h = hi - skip
            while h >= lo and Tone(h, recipe) in omitted:
                h -= 1
            if h >= lo:
                candidates.append(Tone(h, recipe))
    return min(candidates, key=s.key, default=None)


def price(s, t):
    return s.describe(t) if t is not None else None


def compatible_points(states):
    return [(q.link, q.example) for q in states if q.example is not None]


def exact_point(link, point):
    return dict(
        site=link.name if point else "reference", values=[str(t) for t in point] if point else []
    )


def actual_network(ref, link, point):
    return ref if point is None else link.network(ref, point)


def directions(link, threshold, low):
    """A(f), B(f), C(f), D(f) for a necessary inequality at actual f."""
    n, d, m, z = link.n, link.d, link.m, link.z
    sign = 1 if not low else -1
    ratio = threshold**2

    def mix(x, y, weight):
        return scale(add(scale(x, ratio.denominator), scale(y, -ratio.numerator)), sign * weight)

    nr, ni = cross(n, m)
    dr, di = cross(d, z)
    a = mix(cross(n, n)[0], cross(d, d)[0], 1)
    b = mix(nr, dr, 2)
    c = mix(ni, di, -2)
    e = mix(cross(m, m)[0], cross(z, z)[0], 1)

    def expand(p, odd):
        q = [F(0)] * (2 * len(p))
        for i, v in enumerate(p):
            j = 2 * i + odd
            q[j] = v * TAU**j
        return q

    return integer_polys(expand(a, 0), expand(b, 0), expand(c, 1), expand(e, 0))


def deviation(poly, h, delta):
    """Center coefficient and an absolute Taylor remainder on the closed window."""
    centered = [0] * len(poly)
    for j, v in enumerate(poly):
        for i in range(j + 1):
            centered[i] += v * math.comb(j, i) * h ** (j - i)
    return centered[0], sum(abs(x) * delta**i for i, x in enumerate(centered) if i)


def window_constraint(polys, region, h, d):
    """Enclose a possible non-failure anywhere in [h-d,h+d] at its midpoint.

    R is fixed and positive. X=f*l-k/f is increasing, so its magnitude and
    deviation are bounded by the polygon vertices at the two endpoints.
    """
    values = [deviation(p, h, d) for p in polys]
    (a, da), (b, db), (c, dc), (e, de) = values
    rmax = region.r[1]
    xmax = max(abs(x) for edge in (h - d, h + d) for x in region.xrange(edge))
    dx = max(
        abs(reactance(edge, v) - reactance(h, v))
        for edge in (h - d, h + d)
        for v in region.vertices
    )
    # Bound motion of X in the combination a*x*x + c*x at once.
    slope = max(
        abs(a * (x + y) + c)
        for x in region.xrange(h)
        for side in (h - d, h + d)
        for y in region.xrange(side)
    )
    gap = da * (rmax * rmax + xmax * xmax) + db * rmax + dc * xmax + de + slope * dx
    vals = integer_polys([a, b, c, e - gap])[0]
    return Constraint(h, *(vals + (0,) * (4 - len(vals))))


def miss_tests(link, band, guard, h):
    n, d, m, z = link.values(h)
    tests = [Constraint(h, *compare_forms(n, m, d, z, (frac(band.maximum) + guard) ** 2))]
    if frac(band.minimum) > guard:
        tests.append(
            Constraint(
                h, *(-x for x in compare_forms(n, m, d, z, (frac(band.minimum) - guard) ** 2))
            )
        )
    return tuple(tests)


def exclude_cell(region, tests, extra, fuel, level=0):
    """Three results. Empty means proven infeasible. Unknown never counts as empty."""
    box = enclose(region, (*extra, *tests), 3)
    if box is None:
        return "empty", None, 1
    trial = box.center()
    if compatible(trial, (*extra, *tests)):
        return "possible", trial, 1
    if level == 0:
        p = next(examples(box, (*extra, *tests), 1), None)
        if p is not None:
            return "possible", p, 1
    if fuel < 3 or level >= 13:
        return "open", None, 1
    # R couples the quadrature constraints. With R fixed, each disk gives
    # a strip. Inclusive halves also handle overlapping exterior disks.
    widths = [float((b - a) / (a + b)) for a, b in box.bounds()]
    axis = 0 if widths[0] > 1e-10 and level % 4 != 3 else max(range(3), key=widths.__getitem__)
    children = next((pair for test in (*extra, *tests) if (pair := test.split_gap(box))), None)
    if children is None:
        children = box.split(axis)
    if not children:
        return "open", None, 1
    used = 1
    answer = "empty"
    for child in children:
        if used >= fuel:
            return "open", None, used
        v, point, n = exclude_cell(child, tests, extra, fuel - used, level + 1)
        used += n
        if v == "possible":
            return v, point, used
        if v == "open":
            answer = v
    return answer, None, used


def harder(state, extra, point):
    """Push a witnessed escape toward a price-limiting boundary.

    Evaluate only trial points that still satisfy the measured constraints.
    The heuristic affects speed. It never justifies an exclusion.
    """
    box = enclose(state.box, (*extra, *state.tests), 2)
    if not box:
        return point
    tests = extra + state.tests
    # Compare slack against each offending boundary, normalized by the
    # squared denominator and coefficient scale to avoid favouring one tone.
    metrics = []
    for e in extra:
        n, d, m, z = state.link.values(e.hz)
        scalar = max(abs(e.a), abs(e.b), abs(e.c), abs(e.d), 1)
        metrics.append((e, d, z, F(norm(d) + norm(z), scalar)))

    def score(p):
        r, l, k = p
        vals = []
        for e, d, z, factor in metrics:
            x = reactance(e.hz, (l, k))
            mag = (d[0] * r - d[1] * x + z[0]) ** 2 + (d[1] * r + d[0] * x + z[1]) ** 2
            vals.append(-e.residual(p) * factor / mag)
        return min(vals)

    best = score(point)
    for r in dict.fromkeys([box.r[0], box.r[1], point[0]]):
        strip = enclose(Region((r, r), box.vertices), tests, 1)
        if not strip:
            continue
        center = strip.center()
        for u, v in strip.vertices:
            for k in (10**6, 16):
                cand = (r, u + (center[1] - u) / k, v + (center[2] - v) / k)
                if compatible(cand, tests):
                    rank = score(cand)
                    if rank > best:
                        best, point = rank, cand
                    break
    return point


def challenge(state, band, guard, freq, source, fuel=63):
    """Try to falsify one commanded measurement. Retain the counterexample."""
    link = state.link
    used = 0

    def attempt(h):
        nonlocal used
        need = miss_tests(link, band, guard, h)
        decision, pt, n = exclude_cell(state.box, state.tests, need, fuel)
        if decision == "possible":
            pt = harder(state, need, pt)
        used += n
        return decision, pt

    if not source:
        ans, pt = attempt(freq)
        return ans, pt, used
    for h in (freq, freq - source, freq + source):
        ans, pt = attempt(h)
        if ans != "empty":
            return ans, pt, used
    limits = [(frac(band.maximum) + guard, False)]
    if frac(band.minimum) > guard:
        limits.append((frac(band.minimum) - guard, True))
    polys = [directions(link, g, side) for g, side in limits]
    queue = [(F(freq), F(source))]
    visits = 0
    while queue:
        h, d = queue.pop()
        visits += 1
        necessary = tuple(window_constraint(p, state.box, h, d) for p in polys)
        cover, envelope, n = exclude_cell(state.box, state.tests, necessary, min(fuel, 7))
        used += n
        if cover == "empty":
            continue
        ans, pt = attempt(h)
        if ans != "empty":
            return ans, pt, used
        if visits > 80 or d < F(1, 512):
            return "open", None, used
        queue.extend([(h - d / 2, d / 2), (h + d / 2, d / 2)])
    return "empty", None, used


def difference(a, b):
    p = add(multiply(a.numerator, b.denominator), scale(multiply(b.numerator, a.denominator), -1))
    q = multiply(a.denominator, b.denominator)
    num, den = integer_polys(p, q)
    x, y = primitive(magnitude(num), magnitude(den))
    return Response(0, num, den, x, y)


def distinguish(s, refmenu, a, b, excluded):
    """Least-price separation at a calibrated frequency for two concrete units."""
    diff = difference(a, b)
    if not any(diff.numerator):
        return dict(reason="identical_transfer")
    choices = {}
    for recipe in s.recipes:
        clauses = (Clause(diff.q, True), Clause(diff.above(2 * frac(recipe.guard)), True))
        rows = []
        for l, h in refmenu[recipe.name]:
            rows.extend(command_spans(clauses, l, h, 0))
        choices[recipe.name] = rows
    t = choose(s, choices, excluded)
    return dict(reason="separable" if t else "overlapping_disks", tone=price(s, t), spans=choices)


def envelope(link, region):
    limits = region.physical(link)
    values = [v for v in region.vertices]
    resonances = span(k / l for l, k in values)
    return dict(
        site=link.name,
        bounds={name: list(map(float, item)) for name, item in zip("rlc", limits)},
        resonance_hz=[math.sqrt(float(v)) for v in resonances],
        exact_r=[str(x) for x in region.r],
        exact_lk=[[str(x), str(y)] for x, y in region.vertices],
    )


def point_as_record(ref, link, pt, menu):
    return dict(
        **exact_point(link, pt),
        values_si=list(map(float, link.physical(pt))) if pt else [],
        example=actual_network(ref, link, pt),
        forced=menu,
    )


def ref_rival(s, states, seen):
    """Find one explicit alternative to the nominal board. Used only to propose a test."""
    byname = {x.link.name: x for x in states}
    preferred = ["link:0,out", "link:in,out"]
    order = [byname[name] for name in preferred if name in byname] + [
        q for q in states if q.link.name not in preferred
    ]
    spans = []
    for b in s.bands:
        marks = sorted({b.lo, b.hi, *[t.hz for t in seen if b.lo <= t.hz <= b.hi]})
        spans.extend((h / l, l, h) for l, h in zip(marks, marks[1:]) if h - l >= 4)
    for _, a, b in sorted(spans, reverse=True)[:6]:
        h = round(math.sqrt(a * b))
        for state in order[:16]:
            link = state.link
            (r0, r1), (u0, u1), (v0, v1) = state.domain.bounds()
            lo = max(u0, v0 / (h * h))
            hi = min(u1, v1 / (h * h))
            if hi < lo:
                continue
            for r in (r0, r0 * 10, r0 * 100, (r0 + r1) / 2):
                if r > r1:
                    continue
                pt = (r, hi, hi * h * h)
                if not compatible(pt, state.tests):
                    continue
                x, y = link.at(pt, h)
                if grade(s.band(h), x, y, 2 * min(frac(p.guard) for p in s.recipes)) == "fail":
                    return link, pt
    return None


def compress(s, menu, omitted):
    """Price ties use the established descending frequency rule."""
    item = choose(s, menu, omitted)
    return s.cost(item) if item else None


def analyze(data, limit=18):
    s, ref, installed, rows, ranges = context(data)
    source = data["source_hz"]
    require(type(limit) is int and 1 <= limit <= 64, "invalid search budget")
    for tone in installed:
        v = voltage(ref, tone.hz)
        require(
            decision(s.band(tone.hz), abs(v), s.recipe(tone.recipe).guard) == "pass",
            "the reference does not pass the installed checks",
        )
    proposal = dict(
        format="nullbench-inverse-report/1",
        input_id=digest(data),
        search_limit=limit,
        source_hz=source,
        installed=len(installed),
        readings=len(rows),
        grades=[v[-1] for v in rows],
        status=None,
        action=None,
    )
    if any(v[-1] != "pass" for v in rows[: len(installed)]):
        proposal.update(status="installed_blocked")
        return proposal
    seen = {t for t, *_ in rows}
    caught = [t for t, *_, grade_value in rows[len(installed) :] if grade_value == "fail"]
    if caught:
        usable = [
            t
            for t in caught
            if decision(s.band(t.hz), abs(voltage(ref, t.hz)), s.recipe(t.recipe).guard) == "pass"
        ]
        proposal.update(
            status="observed_failure" if usable else "control_blocked",
            action=price(s, min(usable, key=s.key)) if usable else None,
        )
        return proposal
    states, discarded, baseline = infer(s, ref, rows, ranges, data["mode"])
    proposal.update(
        excluded=discarded,
        nominal_compatible=baseline,
        remaining=[envelope(q.link, q.box) for q in states],
        cuts=[],
        attempts=[],
    )
    if not states and not baseline:
        proposal.update(status="inconsistent")
        return proposal
    control = Response.from_net(ref)
    safe = bounds_menu(s, control, source, True)
    proposal["control"] = safe
    if not choose(s, safe, seen):
        proposal["status"] = "no_control"
        return proposal
    menu = safe
    initial = compatible_points(states)
    if baseline:
        candidate = ref_rival(s, states, seen)
        if candidate is None:
            proposal["status"] = "reference_possible"
            return proposal
        link, point = candidate
        initial = [(link, None), candidate]
    examples_seen = []

    def cut(link, pt):
        nonlocal menu
        if (link, pt) in examples_seen:
            return False
        response = link.response(pt)
        forced = bounds_menu(s, response, source, False, safe)
        proposal["cuts"].append(point_as_record(ref, link, pt, forced))
        menu = meet(menu, forced)
        examples_seen.append((link, pt))
        return True

    for link, point in initial:
        cut(link, point)
        if not choose(s, menu, seen) and len(examples_seen) > 1:
            break
    if not examples_seen:
        proposal.update(status="inference_open")
        return proposal
    skipped = set()
    confirmed = None
    for step in range(limit):
        tone = choose(s, menu, seen | skipped)
        if tone is None:
            break
        if skipped:
            # An unresolved boundary is left in the lower-bound calculation.
            # Seek a useful interior test before spending all time at the edge.
            rows_here = menu[tone.recipe]
            a, b = next((a, b) for a, b in rows_here if a <= tone.hz <= b)
            if step % 2 and a < b:
                e = Tone((a + b) // 2, tone.recipe)
                if e not in (seen | skipped):
                    tone = e
        spent = 0
        for state in states:
            verdict, pt, visits = challenge(
                state, s.band(tone.hz), 2 * frac(s.recipe(tone.recipe).guard), tone.hz, source
            )
            spent += visits
            if verdict == "possible":
                require(pt is not None and compatible(pt, state.tests), "invalid adversarial point")
                require(
                    cut(state.link, pt) and not has(menu, tone),
                    "cut did not remove the tested command",
                )
                proposal["attempts"].append(
                    dict(tone=tone.to_dict(), tested=spent, cut=len(examples_seen) - 1)
                )
                break
            if verdict == "open":
                skipped.add(tone)
                proposal["attempts"].append(dict(tone=tone.to_dict(), tested=spent, open=True))
                break
        else:
            confirmed = tone
            proposal["attempts"].append(dict(tone=tone.to_dict(), tested=spent, certified=True))
            break
    floor = compress(s, menu, seen)
    proposal["lower_us"] = floor
    if confirmed:
        require(floor is not None and floor <= s.cost(confirmed), "invalid price bound")
        proposal.update(
            status="guaranteed",
            action=price(s, confirmed),
            gap_us=s.cost(confirmed) - floor,
            minimum=s.cost(confirmed) == floor,
        )
        return proposal
    proposal["status"] = "search_open" if floor is not None else "no_single"
    return proposal
