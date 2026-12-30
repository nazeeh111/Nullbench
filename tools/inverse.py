"""Exact inverse models of an unknown resonant path in a passive network.

At one candidate attachment, H=(N*W+M)/(D*W+Z).  W is the impedance
of an additional series path, or the admittance of a parallel network
inserted in series with an existing part.  Both cases use three positive,
continuous unknowns.  This module receives no faulty netlist or design ID.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache

from nullbench.forest import TAU, Response, magnitude, primitive
from nullbench.model import circuit, require
from tools.branch_box import add, multiply

# Reactance is X = f*l - k/f in the normalized coordinates. The fixed
# precision below rounds *out*, after exact integer sign comparisons.
SCALE = 10**13


def frac(value):
    return value if isinstance(value, F) else F(str(value))


def outward(x, upper):
    n = x.numerator * SCALE
    return F(-((-n) // x.denominator) if upper else n // x.denominator, SCALE)


def span(values):
    a = tuple(values)
    return min(a), max(a)


def trim(p):
    n = len(p)
    while n > 1 and p[n - 1] == 0:
        n -= 1
    return tuple(p[:n])


def integer_polys(*parts):
    den = math.lcm(*(x.denominator for p in parts for x in p))
    rows = [[int(x * den) for x in p] for p in parts]
    g = math.gcd(*(x for row in rows for x in row))
    require(g > 0, "no driven response")
    return tuple(trim(tuple(x // g for x in row)) for row in rows)


def times_iw(p, w):
    """Return the two quadratures with a shared scale supplied by the caller."""
    x, y = 0, 0
    for a in reversed(p):
        x, y = a - w * y, w * x
    return x, y


def norm(v):
    return v[0] * v[0] + v[1] * v[1]


def mul(a, b):
    return (a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0])


def minus_times(a, b, w):
    re, im = mul(b, w)
    return a[0] - re, a[1] - im


def form(a, b):
    """Coefficients of |a*(R+iX)+b|^2."""
    return (norm(a), 2 * (a[0] * b[0] + a[1] * b[1]), 2 * (a[0] * b[1] - a[1] * b[0]), norm(b))


def compare_forms(a, b, c, d, multiplier):
    p, q = multiplier.numerator, multiplier.denominator
    return tuple(x * q - y * p for x, y in zip(form(a, b), form(c, d), strict=True))


@dataclass(frozen=True)
class Link:
    kind: str
    ends: tuple
    n: tuple
    d: tuple
    m: tuple
    z: tuple

    @property
    def name(self):
        return "series:" + self.ends[0] if self.kind == "series" else "link:" + ",".join(self.ends)

    @lru_cache(maxsize=8192)
    def values(self, hz):
        omega = frac(hz) * TAU
        length = max(map(len, (self.n, self.d, self.m, self.z)))
        factors = [omega.denominator ** (length - 1 - i) for i in range(length)]

        def quad(coeff):
            return times_iw([x * factors[i] for i, x in enumerate(coeff)], omega.numerator)

        n, d, m, z = map(quad, (self.n, self.d, self.m, self.z))
        require(norm(d) > 0, "reference has a pole at the observation")
        require(d[0] * z[0] + d[1] * z[1] >= 0, "nonpassive driving point")
        return n, d, m, z

    def at(self, point, hz):
        """Exact complex transfer, including the nominal (no path) case."""
        n, d, m, z = self.values(hz)
        if point is not None:
            r, l, k = point
            x = reactance(hz, (l, k))
            p = mul(n, (r, x))
            q = mul(d, (r, x))
            n = p[0] + m[0], p[1] + m[1]
            d = q[0] + z[0], q[1] + z[1]
        p = mul(n, (d[0], -d[1]))
        return F(p[0], norm(d)), F(p[1], norm(d))

    def observation(self, hz, re, im, error):
        n, d, m, z = self.values(hz)
        re, im, error = map(frac, (re, im, error))
        den = math.lcm(re.denominator, im.denominator, error.denominator)
        w = int(re * den), int(im * den)
        num = minus_times((n[0] * den, n[1] * den), d, w)
        const = minus_times((m[0] * den, m[1] * den), z, w)
        ints = compare_forms(num, const, d, z, int(error * den) ** 2)
        g = math.gcd(*ints) or 1
        return Constraint(frac(hz), *(x // g for x in ints))

    def response(self, point):
        if point is None:
            p, q = self.n, self.d
        else:
            r, l, k = point
            # W = R + s*L + 1/(s*C), s = j*tau*f.
            w = (k * TAU, r, l / TAU)
            p, q = integer_polys(
                add(multiply(w, self.n), (0, *self.m)), add(multiply(w, self.d), (0, *self.z))
            )
        a, b = primitive(magnitude(p), magnitude(q))
        return Response(0, p, q, a, b)

    def physical(self, point):
        r, l, k = point
        if self.kind == "series":
            return 1 / r, 1 / (TAU * k), l / TAU
        return r, l / TAU, 1 / (TAU * k)

    def region(self, domain):
        r, l, c = (tuple(map(frac, pair)) for pair in domain)
        if self.kind == "series":
            r, l, c = (1 / r[1], 1 / r[0]), c, l
        u, v = (TAU * l[0], TAU * l[1]), (1 / (TAU * c[1]), 1 / (TAU * c[0]))
        return Region(
            r, tuple(dict.fromkeys(((u[0], v[0]), (u[1], v[0]), (u[1], v[1]), (u[0], v[1]))))
        )

    def network(self, ref, point):
        """Physical R/L/C netlist for a single compatible example, rounded to floats."""
        values = list(map(float, self.physical(point)))
        used = {x for _, a, b, _ in ref for x in (a, b)}
        names = {x for x, *_ in ref}

        def free():
            key = next(f"nb{i}" for i in range(24) if f"nb{i}" not in used)
            used.add(key)
            return key

        ids = [
            next(kind + str(i) for i in range(1, 24) if kind + str(i) not in names)
            for kind in "RLC"
        ]
        net = [list(p) for p in ref]
        if self.kind == "series":
            old = next(p for p in net if p[0] == self.ends[0])
            end = old[2]
            old[2] = free()
            edges = [(old[2], end)] * 3
        else:
            a, b = self.ends
            u, v = free(), free()
            edges = [(a, u), (u, v), (v, b)]
        net.extend(
            [[name, a, b, value] for name, (a, b), value in zip(ids, edges, values, strict=True)]
        )
        return circuit(net)


def links(net, mode="either"):
    """Expand a single set of rooted forests for ALL placements.

    A spanning forest on two rooted components contributes to the reference.
    Removing a connection leaves one floating component, which can be joined
    to either root. Recording all such joins gives every coefficient of the
    extra admittance without repeating a circuit solve for each pair.
    """
    require(mode in {"link", "series", "either"}, "invalid attachment family")
    circuit(net)
    nodes = ["0", "in"] + sorted({x for _, a, b, _ in net for x in (a, b)} - {"in", "0"})
    size = len(nodes)
    require(len(net) <= 15 and size <= 10, "leave room for a path of three parts and two nodes")
    out = nodes.index("out")
    edges = []
    for ident, a, b, value in net:
        v = frac(value)
        e = {"C": 1, "R": 0, "L": -1}[ident[0]]
        edges.append((nodes.index(a), nodes.index(b), e, v if e == 1 else 1 / v))
    sites = [
        ("link", (nodes[a], nodes[b]), a, b)
        for a, b in itertools.combinations(range(size), 2)
        if b >= 2 and mode != "series"
    ]
    sites.extend(
        ("series", (ident,), idx, None)
        for idx, (ident, *_) in enumerate(net)
        if mode != "link" and max(edges[idx][:2]) >= 2
    )
    require(sites, "no possible placement")
    # A common shift makes every Laurent exponent nonnegative.
    shift = size
    length = 2 * shift + 1

    def empty():
        return [[F(0)] * length for _ in range(2)]

    base = empty()
    side = [empty() for _ in sites]

    def groups(subset):
        p = list(range(size))

        def find(x):
            while p[x] != x:
                x = p[x]
            return x

        e = shift
        w = F(1)
        for i in subset:
            a, b, t, v = edges[i]
            u, vv = find(a), find(b)
            if u == vv or max(u, vv) < 2:
                return None
            p[max(u, vv)] = min(u, vv)
            e += t
            w *= v
        return [find(i) for i in range(size)], e, w

    def include(row, on, exp, weight):
        row[1][exp] += weight
        if on:
            row[0][exp] += weight

    for num in [size - 2] if mode == "series" else [size - 2, size - 3]:
        for subset in itertools.combinations(range(len(edges)), num):
            g = groups(subset)
            if not g:
                continue
            comp, e, weight = g
            if num == size - 2:
                include(base, comp[out] == 1, e, weight)
                # Inserting a parallel RLC in series changes y to y*W/(W+y).
                # The constant coefficients are y times the no-edge forest.
                if mode != "link":
                    for row, (kind, _, a, b) in zip(side, sites, strict=True):
                        if kind == "series" and a not in subset:
                            _, _, exp, value = edges[a]
                            include(row, comp[out] == 1, e + exp, weight * value)
            else:
                for row, (kind, _, a, b) in zip(side, sites, strict=True):
                    if kind != "link":
                        continue
                    u, v = sorted((comp[a], comp[b]))
                    if u < 2 <= v:
                        include(row, comp[out] == 1 or (comp[out] == v and u == 1), e, weight)
    require(any(base[1]), "singular reference network")
    for (kind, label, _, _), row in zip(sites, side, strict=True):
        parts = [*base, *row]
        first = next(i for i in range(length) if any(p[i] for p in parts))
        yield Link(kind, label, *integer_polys(*(p[first:] for p in parts)))


def reactance(hz, vertex):
    u, v = vertex
    return hz * u - v / hz


def minimum(a, b, dom):
    l, h = dom
    values = [l * (a * l + b), h * (a * h + b)]
    if a > 0 and 2 * a * l <= -b <= 2 * a * h:
        values.append(F(-b * b, 4 * a))
    return min(values)


def restrict(a, b, c, bounds):
    """Outward hull of the closed solutions of a*x*x+b*x+c <= 0."""
    lo, hi = bounds
    if minimum(a, b, bounds) + c > 0:
        return None
    if not a:
        if b > 0:
            hi = min(hi, outward(F(-c, b), True))
        elif b < 0:
            lo = max(lo, outward(F(-c, b), False))
        return lo, hi
    c = F(c)
    d = c.denominator
    aa, bb, cc = a * d, b * d, c.numerator
    delta = bb * bb - 4 * aa * cc
    if delta < 0:
        return bounds
    if aa < 0:
        # Only discard an end if that end strictly violates the constraint.
        bad_l = lo * (a * lo + b) + c > 0
        bad_h = hi * (a * hi + b) + c > 0
        if not bad_l and not bad_h:
            return bounds
        aa, bb = -aa, -bb
    floor = math.isqrt(delta * SCALE * SCALE)
    top = floor + int(floor * floor != delta * SCALE * SCALE)

    def bot(sign, k):
        return F((-bb * SCALE + sign * k) // (2 * aa), SCALE)

    def up(sign, k):
        return F(-((bb * SCALE - sign * k) // (2 * aa)), SCALE)

    if a > 0:
        lo, hi = max(lo, bot(-1, top)), min(hi, up(1, top))
    elif bad_l:
        lo = max(lo, bot(1, floor))
    elif bad_h:
        hi = min(hi, up(-1, floor))
    require(lo <= hi, "invalid root enclosure")
    return lo, hi


def clip(poly, hz, bound, side):
    """Sutherland-Hodgman clipping on a rational line, including touches."""
    if not poly:
        return ()
    result = []
    a = poly[-1]
    x = side * (reactance(hz, a) - bound)
    for b in poly:
        y = side * (reactance(hz, b) - bound)
        if x < 0 < y or y < 0 < x:
            t = x / (x - y)
            result.append(tuple(u + t * (v - u) for u, v in zip(a, b, strict=True)))
        if y >= 0:
            result.append(b)
        a, x = b, y
    return tuple(dict.fromkeys(result))


@dataclass(frozen=True)
class Constraint:
    hz: F
    a: int
    b: int
    c: int
    d: int

    def residual(self, point):
        r, l, k = point
        x = reactance(self.hz, (l, k))
        return self.a * (r * r + x * x) + self.b * r + self.c * x + self.d

    def split_gap(self, region):
        """A concave inequality can forbid an entire strip of reactance."""
        if self.a >= 0:
            return ()
        lo, hi = region.xrange(self.hz)
        mid = F(-self.c, 2 * self.a)
        if not lo < mid < hi:
            return ()
        term = self.d + minimum(self.a, self.b, region.r)
        if mid * (mid * self.a + self.c) + term <= 0:
            return ()
        left = restrict(self.a, self.c, term, (lo, mid))
        right = restrict(self.a, self.c, term, (mid, hi))
        if left and right and left[1] >= right[0]:
            return ()
        out = []
        for cut, side in ((left, -1), (right, 1)):
            if cut:
                v = clip(region.vertices, self.hz, cut[1 if side < 0 else 0], side)
                if v:
                    out.append(Region(region.r, v))
        return tuple(out) if out and region not in out else ()

    @lru_cache(maxsize=8192)
    def project(self, region):
        a, b, c, d = self.a, self.b, self.c, self.d
        # A small, conservative integer inequality accelerates projection.
        # R is positive. For either sign of X a unit lost on rounding C
        # is absorbed by subtracting (X^2 + 1), which dominates |X|.
        # Inclusion tests and lower-bound examples keep the full coefficients.
        bits = max(abs(v).bit_length() for v in (a, b, c, d)) - 196
        if bits > 0:
            a, b, c, d = (a >> bits) - 1, b >> bits, c >> bits, (d >> bits) - 1
        x = region.xrange(self.hz)
        r = restrict(a, b, d + minimum(a, c, x), region.r)
        if r is None:
            return None
        interval = restrict(a, c, d + minimum(a, b, r), x)
        if interval is None:
            return None
        left, right = interval
        v = region.vertices
        if left > x[0]:
            v = clip(v, self.hz, left, 1)
        if right < x[1]:
            v = clip(v, self.hz, right, -1)
        return Region(r, v) if v else None


@dataclass(frozen=True)
class Region:
    r: tuple
    vertices: tuple

    def xrange(self, hz):
        return span(reactance(hz, v) for v in self.vertices)

    def bounds(self):
        return self.r, span(x for x, y in self.vertices), span(y for x, y in self.vertices)

    def physical(self, link):
        a, b, c = self.bounds()
        return [span(link.physical(x)[i] for x in itertools.product(a, b, c)) for i in range(3)]

    def center(self):
        return (sum(self.r) / 2, *(sum(coord) / len(coord) for coord in zip(*self.vertices)))

    def split(self, axis):
        """Inclusive halves. No points are lost at the split."""
        lo, hi = self.bounds()[axis]
        if hi == lo:
            return []
        middle = (lo + hi) / 2
        if axis == 0:
            return [Region(r, self.vertices) for r in ((lo, middle), (middle, hi))]

        def half(s):
            v = self.vertices
            axis_i = axis - 1
            out = []
            p = v[-1]
            for q in v:
                a, b = p[axis_i] - middle, q[axis_i] - middle
                if a * b < 0:
                    t = a / (a - b)
                    out.append(tuple(x + (y - x) * t for x, y in zip(p, q)))
                if b * s >= 0:
                    out.append(q)
                p = q
            return Region(self.r, tuple(dict.fromkeys(out)))

        return [half(-1), half(1)]


def enclose(region, tests, rounds=4):
    for _ in range(rounds):
        previous = region
        for test in tests:
            region = test.project(region)
            if region is None:
                return None
        if previous == region:
            break
    return region


def compatible(point, tests):
    return all(t.residual(point) <= 0 for t in tests)


def examples(region, tests, limit=8):
    """Look for explicit interior realizations, never used to exclude any unit."""
    a, b = region.r
    seen = set()
    mid = region.center()
    for x in dict.fromkeys(
        [
            mid[0],
            a,
            b,
            (3 * a + b) / 4,
            (a + 3 * b) / 4,
            *[a + (b - a) * i / 16 for i in range(1, 16, 2)],
        ]
    ):
        piece = enclose(Region((x, x), region.vertices), tests, 1)
        if piece is None:
            continue
        c = piece.center()
        for point in [c, *[(x, (u * 7 + c[1]) / 8, (v * 7 + c[2]) / 8) for u, v in piece.vertices]]:
            if point not in seen and compatible(point, tests):
                seen.add(point)
                yield point
                if len(seen) >= limit:
                    return
