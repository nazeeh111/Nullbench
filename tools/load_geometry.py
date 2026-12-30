"""Loadline's single-frequency, bounded-error calculation.

Measured complex gains follow m(r) = B + A*r/(r+Z), with m(open)=B+A.
A and B are unknown and load-independent. All acceptance comparisons are
rational, including the check of a proposed pair of dual weights or a primal
counterexample. See docs/LOAD-METHOD.md for the argument.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as Q
from functools import cached_property
from math import isqrt

from nullbench.model import require

RESOLUTION = 10**24
GRID = 10**12


def q(x):
    return Q(str(x)) if isinstance(x, float) else Q(x)


def lower(x):
    """Round a nonnegative square root down to a rational grid."""
    return Q(isqrt((x.numerator * RESOLUTION**2) // x.denominator), RESOLUTION)


def upper(x):
    lo = lower(x)
    return lo if lo * lo == x else lo + Q(1, RESOLUTION)


@dataclass(frozen=True)
class C:
    x: Q
    y: Q = Q(0)

    def __add__(self, z):
        return C(self.x + z.x, self.y + z.y) if isinstance(z, C) else C(self.x + z, self.y)

    __radd__ = __add__

    def __neg__(self):
        return C(-self.x, -self.y)

    def __sub__(self, z):
        return self + (-z)

    def __rsub__(self, z):
        return -self + z

    def __mul__(self, z):
        if isinstance(z, C):
            return C(self.x * z.x - self.y * z.y, self.y * z.x + self.x * z.y)
        return C(self.x * z, self.y * z)

    __rmul__ = __mul__

    def __truediv__(self, z):
        if isinstance(z, C):
            return (self * z.conj()) / z.sq()
        return C(Q(self.x, z), Q(self.y, z))

    def conj(self):
        return C(self.x, -self.y)

    def sq(self):
        return self.x * self.x + self.y * self.y

    def bound(self):
        return upper(self.sq())

    def pair(self):
        return [float(self.x), float(self.y)]

    def __complex__(self):
        return complex(float(self.x), float(self.y))


@dataclass(frozen=True)
class Disk:
    value: C
    radius: Q

    def __post_init__(self):
        require(self.radius > 0, "positive disk radius required")

    def holds(self, v):
        return (v - self.value).sq() <= self.radius**2


@dataclass(frozen=True)
class Load:
    ohm: int
    ppm: int

    @property
    def error(self):
        return Q(self.ohm * self.ppm, 1_000_000)

    @property
    def high(self):
        return self.ohm + self.error

    @property
    def low(self):
        return self.ohm - self.error


def terms(a, b, m):
    o, u, v = m
    return (o - u) * (b - a) - (v - u) * b, v - u


def impedance(a, b, m):
    n, d = terms(a, b, m)
    return n / d


def predict(a, m, z, load):
    return m[0] - (m[0] - m[1]) * (a + z) / (load + z)


@dataclass(frozen=True)
class Triple:
    a: Load
    b: Load
    readings: tuple[Disk, Disk, Disk]

    def __post_init__(self):
        require(0 < self.a.low <= self.a.high < self.b.low <= self.b.high, "unordered pilots")
        require(len(self.readings) == 3, "expected open circuit and two loaded readings")

    @cached_property
    def m(self):
        return tuple(x.value for x in self.readings)

    @cached_property
    def u(self):
        return tuple(x.radius for x in self.readings)

    def parameters(self, role):
        """The two extremal calibration corners, including independent pilot tolerances."""
        require(role in ("dut", "control"), "unknown role")
        return (self.a.high, self.b.low) if role == "dut" else (self.a.low, self.b.high)

    @cached_property
    def reason(self):
        o, v, w = self.m
        i, j, k = self.u
        if (w - v).sq() <= (j + k) ** 2 or lower((w - v).sq()) <= j + k:
            return "indistinguishable pilots"
        if (o - v).sq() <= (i + j) ** 2 or (o - w).sq() <= (i + k) ** 2:
            return "indistinguishable open"
        # At the least favorable corner, contain Z for every phasor in one
        # disk. Re Z is then positive at every other pilot setting as well.
        z, r = self.enclosure(*self.parameters("dut"))
        if z.x <= r:
            return "passivity unresolved"
        return None

    def enclosure(self, a, b, da=0, db=0):
        z = impedance(a, b, self.m)
        o, v, w = self.m
        i, j, k = self.u
        num = (b - a) * i + (a + z).bound() * j + (b + z).bound() * k
        num += da * ((v - o).bound() + i + j) + db * ((o - w).bound() + i + k)
        return z, num / (lower((w - v).sq()) - j - k)

    @cached_property
    def ball(self):
        require(not self.reason, self.reason)
        return self.enclosure(self.a.ohm, self.b.ohm, self.a.error, self.b.error)

    def test(self, role, load, threshold):
        """For DUT demand T<q under weakest load. For control demand T>q under strongest."""
        require(not self.reason, self.reason)
        a, b = self.parameters(role)
        return Boundary(self, role, a, b, load.high if role == "dut" else load.low, q(threshold))


def parameters_at(t):
    """A rational unit circle, including the negative real axis at the endpoints."""
    require(type(t) is int and -GRID <= t <= GRID, "invalid circle parameter")
    v = GRID - abs(t)
    d = v * v + t * t
    return Q(v * v - t * t, d), Q(2 * t * v, d)


@dataclass(frozen=True)
class Boundary:
    triple: Triple
    role: str
    a: Q
    b: Q
    r: Q
    target: Q

    def __post_init__(self):
        require(0 < self.target < 1 and self.r > 0, "invalid retention or load")

    @cached_property
    def k(self):
        return self.r / self.target

    @cached_property
    def pd(self):
        n, d = terms(self.a, self.b, self.triple.m)
        return n + d * self.r, d

    @cached_property
    def sign_ok(self):
        p, d = self.pd
        diff = p.sq() - self.k**2 * d.sq()
        return diff > 0 if self.role == "dut" else diff < 0

    @cached_property
    def forms(self):
        """|P+K exp(i*t)D|^2 and three disk radii squared as affine circle forms."""
        p, d = self.pd
        k = self.k
        z = p * d.conj() * (2 * k)
        lhs = (p.sq() + k * k * d.sq(), z.x, z.y)
        const = self.b - self.a
        c = self.r - self.a
        f = self.r - self.b
        i, j, m = self.triple.u
        return lhs, (
            ((const * i) ** 2, Q(0)),
            ((c * c + k * k) * j * j, 2 * c * k * j * j),
            ((f * f + k * k) * m * m, 2 * f * k * m * m),
        )

    def weights(self, t):
        x, _ = parameters_at(t)
        return tuple(max(upper(h + l * x), Q(1, RESOLUTION)) for h, l in self.forms[1])

    def separates(self, t):
        """Cauchy majorant. Positivity on the entire unit circle is one exact inequality."""
        w = self.weights(t)
        (h, x, y), forms = self.forms
        total = sum(w)
        h -= total * sum(a / u for (a, _), u in zip(forms, w))
        x -= total * sum(b / u for (_, b), u in zip(forms, w))
        return h > 0 and h * h > x * x + y * y

    def contact(self, t):
        """Construct three compatible rational phasors exactly on the forbidden boundary."""
        direction = C(*parameters_at(t)) * self.k
        coeff = (C(self.b - self.a), self.a - self.r - direction, self.r - self.b + direction)
        p, d = self.pd
        residual = p + d * direction
        reach = [lower(c.sq()) * u for c, u in zip(coeff, self.triple.u)]
        total = sum(reach)
        if total == 0 or residual.sq() > total**2:
            return None
        return tuple(
            m - residual * (s / total) / c if s else m
            for m, c, s in zip(self.triple.m, coeff, reach)
        )

    def _slope(self, t):
        """Select the next rational point. Approximation here can only cause abstention."""
        x, y = parameters_at(t)
        (_, b, c), forms = self.forms
        w = self.weights(t)
        return b + abs(c) * x / abs(y) - sum(w) * sum(l / u for (_, l), u in zip(forms, w))

    def solve(self):
        if not self.sign_ok:
            return {"status": "blocked", "by": "center"}
        # The nearest point to the *center* often supplies a separating
        # tangent, even when the true minimizer differs. This is just a hint.
        _, x, y = self.forms[0]
        den = upper(x * x + y * y) - x + abs(y)
        t = round(-GRID * y / den) if den else GRID
        if self.separates(t):
            return {"status": "proved", "t": t}
        if self.contact(t) is not None:
            return {"status": "blocked", "by": "contact", "t": t}
        # Minimize an affine form minus the square of a sum of square
        # roots, on the less favorable semicircle (convex in cos(theta)).
        lo, hi = 0, GRID
        side = -1 if self.forms[0][2] > 0 else 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self._slope(mid) > 0:
                lo = mid
            else:
                hi = mid
        for t in (side * lo, side * hi):
            if self.separates(t):
                return {"status": "proved", "t": t}
            if self.contact(t) is not None:
                return {"status": "blocked", "by": "contact", "t": t}
        return {"status": "unresolved"}

    def witness(self, proof):
        require(proof.get("status") == "blocked", "expected a blocking example")
        if proof.get("by") == "center":
            return self.triple.m
        require(proof.get("by") == "contact", "unknown example")
        return self.contact(proof["t"])

    def check(self, proof):
        """No search. Replay the bound or substitute the actual blocking phasors."""
        status = proof.get("status")
        if status == "proved":
            require(self.sign_ok and self.separates(proof["t"]), "invalid separation proof")
        elif status == "blocked":
            m = self.witness(proof)
            require(
                m is not None and all(d.holds(z) for d, z in zip(self.triple.readings, m)),
                "example outside measurement disks",
            )
            z = impedance(self.a, self.b, m)
            require(
                z.x > 0 and m[0] != m[1] and predict(self.a, m, z, self.b) == m[2],
                "example is not a passive fit",
            )
            diff = self.r**2 - self.target**2 * (self.r + z).sq()
            require(
                diff >= 0 if self.role == "dut" else diff <= 0,
                "example passes required strict test",
            )
        else:
            require(status == "unresolved", "unknown proof status")
        return status
