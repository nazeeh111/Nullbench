"""Universal acceptance and failure tests for a series RLC port modification.

The parent network is held fixed. The three added values and frequency vary
independently and continuously. No random samples enter a proof. See
docs/BRANCH-PROOF.md for the reduction to univariate polynomial signs.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from itertools import product, zip_longest
from math import gcd, lcm

from nullbench.forest import TAU, sign
from nullbench.model import Tone, digest, load_case, require
from nullbench.search import cheaper_count, replay
from tools.portproof import network_port


@dataclass(frozen=True)
class Errors:
    r_pct: int = 5
    l_pct: int = 10
    c_pct: int = 5
    source_hz: int = 1

    def __post_init__(self):
        require(
            all(type(e) is int and 0 <= e <= 50 for e in (self.r_pct, self.l_pct, self.c_pct)),
            "tolerances must be integers from zero to 50 percent",
        )
        require(
            type(self.source_hz) is int and 0 <= self.source_hz <= 25, "invalid frequency radius"
        )

    def bounds(self, parts):
        return tuple(
            tuple(F(str(p[3])) * (100 + side * t) / 100 for side in (-1, 1))
            for p, t in zip(parts, (self.r_pct, self.l_pct, self.c_pct), strict=True)
        )


def extension(ref, net):
    require(len(net) == len(ref) + 3 and net[:-3] == ref, "expected the control plus three parts")
    R, L, C = net[-3:]
    old = {n for _, p, q, _ in ref for n in (p, q)}
    require(
        R[0][0] + L[0][0] + C[0][0] == "RLC"
        and R[1] == "out"
        and R[2] == L[1]
        and L[2] == C[1]
        and C[2] in ("0", "in")
        and not {R[2], L[2]} & old,
        "last three parts must form one fresh series branch from out to in or 0",
    )
    return R, L, C


def add(*polys):
    return tuple(sum(t) for t in zip_longest(*polys, fillvalue=0))


def scale(p, v):
    return tuple(x * v for x in p)


def multiply(p, q):
    r = [0] * (len(p) + len(q) - 1)
    for i, x in enumerate(p):
        for j, y in enumerate(q):
            r[i + j] += x * y
    return tuple(r)


def shift(p):
    return (0, *p)


def cross(p, q):
    """Return real and imaginary/omega coefficients of P(iw) conj(Q(iw))."""
    even = [0] * ((len(p) + len(q)) // 2)
    odd = [0] * len(even)
    for i, x in enumerate(p):
        for j, y in enumerate(q):
            z = x * y
            e = (i - j) % 4
            (odd if e % 2 else even)[(i + j) // 2] += z if e < 2 else -z
    return tuple(even), tuple(odd)


@lru_cache(maxsize=100)
def factors(n):
    return tuple(TAU.numerator ** (2 * i) * TAU.denominator ** (2 * (n - 1 - i)) for i in range(n))


def hertz(p):
    """Substitute y=tau^2 f^2 and remove a strictly positive common factor."""
    n = len(p)
    while n > 1 and not p[n - 1]:
        n -= 1
    denom = lcm(*(x.denominator for x in p[:n]))
    p = [x.numerator * (denom // x.denominator) for x in p[:n]]
    if not any(p):
        return (0,)
    s = gcd(*p)
    return tuple((x // s) * k for x, k in zip(p, factors(n), strict=True))


@dataclass(frozen=True)
class Clause:
    # Assert p > 0 (or p >= 0) at every point where all conditions are > 0.
    p: tuple
    strict: bool
    when: tuple = ()


def bounded_sign(p, a, b):
    """Try exact interval Horner evaluation before the tighter sign transform."""
    if type(a) is int and type(b) is int and 0 <= a <= b:
        lo = hi = p[-1]
        for x in reversed(p[:-1]):
            lo = lo * (a if lo >= 0 else b) + x
            hi = hi * (a if hi <= 0 else b) + x
        if lo > 0:
            return 1
        if hi < 0:
            return -1
        if not lo and not hi:
            return 0
    return sign(p, a, b)


def interval(clauses, lo, hi, check=sign):
    """True everywhere, false everywhere, or None requiring subdivision."""
    a = lo * lo
    b = hi * hi
    uncertain = False
    for c in clauses:
        y = check(c.p, a, b)
        if y == 1 or (y == 0 and not c.strict):
            continue
        guards = [check(g, a, b) for g in c.when]
        if -1 in guards or 0 in guards:
            continue
        if y is not None and None not in guards:
            return False
        uncertain = True
    return None if uncertain else True


def first_bad(clauses, lo, hi, check=sign, depth=0):
    """Produce a rational counterexample frequency or prove the entire window."""
    answer = interval(clauses, lo, hi, check)
    if answer is True:
        return None
    mid = F(lo + hi, 2)
    if answer is False:
        return mid
    for x in (lo, hi, mid):
        if interval(clauses, x, x, check) is False:
            return x
    require(depth < 32 and lo < hi, "unresolved continuous boundary")
    left = first_bad(clauses, lo, mid, check, depth + 1)
    return left if left is not None else first_bad(clauses, mid, hi, check, depth + 1)


def command_spans(clauses, lo, hi, radius, check=sign):
    """Find all integer commands for which the closed source window succeeds."""
    spans = []

    def walk(a, b):
        if b < a:
            return
        answer = interval(clauses, a - radius, b + radius, check)
        if answer is False:
            return
        if answer is None and a < b:
            m = (a + b) // 2
            walk(a, m)
            walk(m + 1, b)
            return
        if answer is None and first_bad(clauses, a - radius, b + radius, check) is not None:
            return
        if spans and spans[-1][1] + 1 == a:
            spans[-1][1] = b
        else:
            spans.append([a, b])

    walk(lo + radius, hi - radius)
    return spans


class Port:
    def __init__(self, values):
        n, d, z = values
        self.nn = cross(n, n)[0]
        self.dd = cross(d, d)[0]
        self.zz = cross(z, z)[0]
        self.nr, self.ni = cross(n, z)
        self.dr, self.di = cross(d, z)
        self.regular = (Clause(hertz(self.dd), True), Clause(hertz(self.dr), False))

    @lru_cache(maxsize=256)
    def control(self, threshold, above):
        p = add(self.nn, scale(self.dd, -(threshold**2)))
        return Clause(hertz(scale(p, 1 if above else -1)), False)

    @lru_cache(maxsize=512)
    def quadratic(self, threshold, above, bridge):
        s = 1 if above else -1
        t = threshold**2
        n, d = t.numerator, t.denominator
        A = scale(add(scale(self.nn, d), scale(self.dd, -n)), s)
        B = scale(add(scale(self.nr, bridge * d), scale(self.dr, -n)), 2 * s)
        E = scale(add(scale(self.ni, bridge * d), scale(self.di, -n)), -2 * s)
        D = scale(self.zz, (bridge * d - n) * s)
        return A, B, E, D


def extrema(coefficients, bounds, strict):
    """All four corners, four stationary edges, and a possible interior point."""
    A, B, E, D = coefficients
    R, L, C = bounds
    X = tuple((-1 / c, l) for l, c in zip(L, C, strict=True))
    # Change coordinates to integral endpoints (T*R,T*X), scaling the
    # entire inequality by T^2. Both stationary tests are unchanged.
    T = lcm(*(v.denominator for v in (*R, *X[0], *X[1])))
    R = tuple(int(T * v) for v in R)
    X = tuple(tuple(int(T * v) for v in edge) for edge in X)
    B, E, D = scale(B, T), scale(E, T), scale(D, T * T)
    # y * difference = y*(A R^2 + B R) + A X^2 + y*E*X + y*D.
    # On a convex slice, include the stationary point only when internal.
    # Store its numerator over 4A, strictly positive wherever used.
    four_a = scale(A, 4)
    convex = hertz(A)
    xlin = shift(E)

    def dimension(ends, linear):
        fixed = []
        slopes = []
        for p in ends:
            ap = multiply(A, p)
            fixed.append((multiply(add(ap, linear), p), ()))
            slopes.append(add(scale(ap, 2), linear))
        if ends[0] != ends[1]:
            guards = (convex, hertz(scale(slopes[0], -1)), hertz(slopes[1]))
            fixed.append((scale(multiply(linear, linear), -1), guards))
        return fixed

    rterms = dimension(tuple((r,) for r in R), B)
    xterms = dimension(X, xlin)
    # Common denominators. The endpoint clauses come first for early exclusion.
    result = []
    for (r, rg), (x, xg) in product(rterms, xterms):
        if rg or xg:
            q = add(
                shift(multiply(four_a, D)),
                shift(r if rg else multiply(four_a, r)),
                x if xg else multiply(four_a, x),
            )
        else:
            q = add(shift(D), shift(r), x)
        result.append(Clause(hertz(q), strict, tuple(dict.fromkeys(rg + xg))))
    return tuple(sorted(set(result), key=lambda c: (len(c.when), c.p, c.when)))


def masks(port, parts, errors, band, recipe):
    rlc = errors.bounds(parts)
    bridge = int(parts[-1][2] == "in")
    m = F(str(band.minimum))
    M = F(str(band.maximum))
    extra = 2 * F(str(recipe.guard))

    def candidate(t, above, strict):
        return extrema(port.quadratic(t, above, bridge), rlc, strict)

    if M < extra:
        return {
            "control": (Clause((-1,), True),),
            "installed": (Clause((-1,), True),),
            "failures": {},
        }
    ok_ref = [port.control(M - extra, False)]
    ok_dut = list(candidate(M - extra, False, False))
    if m > 0:
        ok_ref.append(port.control(m + extra, True))
        ok_dut.extend(candidate(m + extra, True, False))
    signs = {"high": candidate(M + extra, True, True)}
    if m > extra:
        signs["low"] = candidate(m - extra, False, True)
    return dict(control=tuple(ok_ref), installed=tuple(ok_dut), failures=signs)


def assess(data, key, prior, errors=Errors(), port=None):
    spec, ref, nets = load_case(data)
    require(key in nets, "unrecognized variant")
    parts = extension(ref, nets[key])
    require(
        replay(data, prior, ref)["verdict"] == "pass"
        and replay(data, prior, nets[key])["verdict"] == "pass",
        "both circuits must first pass the saved suite",
    )
    p = port if port is not None else Port(network_port(ref))
    radius = errors.source_hz
    check = lru_cache(maxsize=24000)(bounded_sign)
    menu = []
    installed = []
    prior_tones = [Tone(**q) for q in prior["legacy"] + prior["added"]]
    for b in spec.bands:
        # D is nonzero and Re(Z/D) >= 0. Thus R+jX+Z/D never vanishes.
        require(
            first_bad(p.regular, b.lo - radius, b.hi + radius, check) is None,
            "could not establish regular passive port over the band",
        )
        for r in spec.recipes:
            form = masks(p, parts, errors, b, r)
            for t in prior_tones:
                if t.recipe != r.name or not b.lo <= t.hz <= b.hi:
                    continue
                row = t.to_dict()
                for role in ("control", "installed"):
                    bad = first_bad(form[role], t.hz - radius, t.hz + radius, check)
                    row[role + "_exception_hz"] = str(bad) if bad is not None else None
                installed.append(row)
            for side, formula in form["failures"].items():
                spans = command_spans(form["control"] + formula, b.lo, b.hi, radius, check)
                for start, end in spans:
                    menu.append(dict(lo=start, hi=end, side=side, recipe=r.name))
    guaranteed = all(
        row[k] is None
        for row in installed
        for k in ("control_exception_hz", "installed_exception_hz")
    )
    require(len(installed) == len(prior_tones), "installed setting ignored")
    for r in spec.recipes:
        spans = sorted((q["lo"], q["hi"]) for q in menu if q["recipe"] == r.name)
        require(
            all(a[1] < b[0] for a, b in zip(spans, spans[1:])), "overlapping universal decisions"
        )
    best = None
    if menu:
        t = min((Tone(q["hi"], q["recipe"]) for q in menu), key=spec.key)
        require(t not in prior_tones, "universal failure already installed")
        best = dict(**t.to_dict(), cost_us=spec.cost(t), cheaper_excluded=cheaper_count(spec, t))
    return dict(
        format="nullbench-continuous-branch/1",
        case_id=digest(data),
        alternative=key,
        prior_id=digest(prior),
        errors=dict(vars(errors)),
        guaranteed_prior=guaranteed,
        installed=installed,
        status="guaranteed" if best and guaranteed else "conditional" if best else "no_command",
        admissible_commands=sum(q["hi"] - q["lo"] + 1 for q in menu),
        intervals=menu,
        witness=best,
    )
