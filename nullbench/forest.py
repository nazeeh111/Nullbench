"""Integer-Hz range certificates via rooted forests and exact polynomial signs.

The proof arithmetic is rational with the constant TAU below. A different
implementation solves complex node voltages at every promoted point.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from itertools import combinations, zip_longest
from math import comb, gcd, lcm, sqrt

from .model import circuit, require

TAU = F("6.28318530717958647692528676655900576839433879875021")


def primitive(a, b):
    both = a + b
    factor = lcm(*(x.denominator for x in both))
    allint = [int(x * factor) for x in both]
    div = gcd(*allint)
    require(div > 0, "identically singular network")
    return tuple(v // div for v in allint[: len(a)]), tuple(v // div for v in allint[len(a) :])


def magnitude(p):
    # Product P(j w) P(-j w), as a polynomial in w squared.
    out = [0] * len(p)
    for i, a in enumerate(p):
        for j in range(i % 2, len(p), 2):
            k = (i + j) // 2
            out[k] += a * p[j] * (-1 if (k + j) % 2 else 1)
    return [v * TAU ** (2 * i) for i, v in enumerate(out)]


def poly(p, x):
    acc = 0
    for a in reversed(p):
        acc = acc * x + a
    return acc


def forests(net):
    """Return Laurent coefficients of the two rooted-forest sums.

    Contracting the two roots into one is enough for cycle rejection.
    Keep the roots separate here so output ancestry is available.
    """
    circuit(net)
    nodes = ["0", "in"] + sorted({p for _, a, b, _ in net for p in [a, b]} - {"in", "0"})
    n = len(nodes)
    out = nodes.index("out")
    edges = []
    for name, a, b, v in net:
        x = F(str(v))
        kind = name[0]
        edges.append(
            (
                nodes.index(a),
                nodes.index(b),
                {"R": 0, "C": 1, "L": -1}[kind],
                x if kind == "C" else 1 / x,
            )
        )
    sums = [{}, {}]
    count = 0
    for tree in combinations(edges, n - 2):
        parents = list(range(n))

        def root(x, parents=parents):
            while parents[x] != x:
                x = parents[x]
            return x

        for a, b, _, _ in tree:
            u, v = root(a), root(b)
            if u == v or max(u, v) < 2:
                break
            parents[max(u, v)] = min(u, v)
        else:
            e = 0
            product = F(1)
            for _, _, k, m in tree:
                e += k
                product *= m
            count += 1
            sums[1][e] = sums[1].get(e, 0) + product
            if root(out) == 1:
                sums[0][e] = sums[0].get(e, 0) + product
    require(count, "network has no rooted forest")
    powers = range(min(sums[1]), max(sums[1]) + 1)
    num, den = primitive(*[[d.get(k, F(0)) for k in powers] for d in sums])
    return count, num, den


@lru_cache(maxsize=4096)
def _basis(degree, a, b):
    # The ith row contains (a+b*t)^i * (1+t)^(degree-i).
    table = []
    for i in range(degree + 1):
        row = [0] * (degree + 1)
        for j in range(i + 1):
            v = comb(i, j) * a ** (i - j) * b**j
            for k in range(degree - i + 1):
                row[j + k] += v * comb(degree - i, k)
        table.append(tuple(row))
    return tuple(zip(*table))


def sign(p, a, b):
    """Bound sign on a closed real interval [a,b]. None means subdivide."""
    if a == b:
        y = poly(p, a)
        return (y > 0) - (y < 0)
    if all(x == 0 for x in p):
        return 0
    pos = neg = True
    for i, row in enumerate(_basis(len(p) - 1, a, b)):
        y = sum(x * v for x, v in zip(row, p))
        if not y and i in (0, len(p) - 1):
            return None
        if y > 0:
            neg = False
        if y < 0:
            pos = False
        if not (pos or neg):
            return None
    return 1 if pos else -1


@dataclass(frozen=True)
class Response:
    trees: int
    numerator: tuple[int, ...]
    denominator: tuple[int, ...]
    p: tuple[int, ...]
    q: tuple[int, ...]

    @classmethod
    def from_net(cls, net):
        n, num, den = forests(net)
        p, q = primitive(magnitude(num), magnitude(den))
        return cls(n, num, den, p, q)

    def gain(self, hz):
        d = poly(self.q, hz**2)
        require(d > 0, "pole on test grid")
        return sqrt(poly(self.p, hz**2) / d)

    def above(self, limit):
        sq = limit**2
        return tuple(
            n * sq.denominator - d * sq.numerator
            for n, d in zip_longest(self.p, self.q, fillvalue=0)
        )

    def certificate(self):
        return {
            "forests": self.trees,
            "P_s": [str(x) for x in self.numerator],
            "Q_s": [str(x) for x in self.denominator],
        }

    def partition(self, band, guard):
        """Maximal contiguous integer intervals by verdict plus traversal stats."""
        g = F(str(guard))
        lower = F(str(band.minimum))
        upper = F(str(band.maximum))
        low_bad = self.above(lower - g) if lower > g else None
        high_bad = self.above(upper + g)
        low_good = self.above(lower + g) if lower else None
        high_good = self.above(upper - g) if upper >= g else None
        result = []
        visited = 0

        def visit(a, b):
            nonlocal visited
            visited += 1

            def s(p):
                return sign(p, a * a, b * b)

            verdict = None
            if s(self.q) == 1:
                lo = s(low_bad) if low_bad else 1
                hi = s(high_bad)
                if lo == -1 or hi == 1:
                    verdict = "fail"
                elif lo is not None and hi is not None:
                    gl = s(low_good) if low_good else 1
                    gh = s(high_good) if high_good else 1
                    if gl == -1 or gh == 1:
                        verdict = "uncertain"
                    elif gl is not None and gh is not None:
                        verdict = "pass"
            if verdict is None:
                require(a < b, f"singularity at {a} Hz")
                mid = (a + b) // 2
                visit(a, mid)
                visit(mid + 1, b)
            elif result and result[-1][2] == verdict and result[-1][1] + 1 == a:
                result[-1][1] = b
            else:
                result.append([a, b, verdict])

        visit(band.lo, band.hi)
        return result, visited


def atlas(spec, response):
    ranges = {}
    nodes = 0
    for r in spec.recipes:
        rows = []
        for b in spec.bands:
            part, visited = response.partition(b, r.guard)
            rows.extend(part)
            nodes += visited
        ranges[r.name] = rows
    require(
        sum(hi - lo + 1 for rows in ranges.values() for lo, hi, _ in rows) == spec.size,
        "grid coverage",
    )
    return {"ranges": ranges, "subintervals": nodes, **response.certificate()}
