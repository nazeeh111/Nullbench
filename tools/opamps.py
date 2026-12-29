"""Fixed, simulation-only op-amp networks and independently derived closed forms.

Use analytic polynomials for the blind measurement environment. The second
implementation stamps real voltage-controlled sources and passive components
in ngspice. These circuits are deliberately outside the passive hardware profile.
"""

from __future__ import annotations

import itertools
import math
from fractions import Fraction as F

from nullbench.forest import TAU, Response, atlas, magnitude, poly, primitive
from nullbench.model import Spec, require
from tools.development import contract

GAIN = 100000
GBWS = (500000, 2000000, 8000000)
NANO = F(1, 10**9)


def families():
    # x and y use the units shown in each component drawing.
    yield (
        contract(
            "sklow",
            "Sallen-Key low-pass",
            [("flat", 1000, 4600, 0.90, 1.08), ("stop", 16000, 22000, 0, 0.27)],
            [1200, 3200, 21600],
        ),
        [10, 12, 15, 18, 22],
        [4.7, 5.6, 6.8, 8.2],
        (15, 6.8),
    )
    yield (
        contract(
            "skhigh",
            "Sallen-Key high-pass",
            [("stop", 1200, 3500, 0, 0.27), ("flat", 11500, 24000, 0.875, 1.08)],
            [1400, 18000, 22600],
        ),
        [1000, 1200, 1500, 1800, 2200],
        [2200, 2700, 3000, 3900],
        (1500, 3000),
    )
    yield (
        contract(
            "shelf",
            "Inverting shelving filter",
            [("low", 600, 1250, 0.90, 1.07), ("high", 13000, 26000, 0.13, 0.355)],
            [700, 21200, 25300],
        ),
        [0.56, 0.82, 1, 1.2, 1.5],
        [3.3, 3.9, 4.7, 5.6],
        (1, 4.7),
    )
    yield (
        contract(
            "mfb",
            "Multiple-feedback band-pass",
            [
                ("low", 1000, 2500, 0, 0.3),
                ("main", 5500, 8100, 0.65, 1.12),
                ("high", 18000, 25000, 0, 0.315),
            ],
            [1100, 6800, 24000],
        ),
        [2.7, 3, 3.3, 3.6, 3.9],
        [2700, 3000, 3300, 3900],
        (3.3, 3300),
    )
    yield (
        contract(
            "cancel",
            "Band rejection by active summation",
            [
                ("low", 1000, 3000, 0.92, 1.1),
                ("reject", 6750, 6950, 0, 0.14),
                ("high", 15500, 26000, 0.92, 1.1),
            ],
            [1500, 6840, 24000],
        ),
        [3, 3.15, 3.3, 3.45, 3.6],
        [3000, 3160, 3300, 3480],
        (3.3, 3300),
    )


def cases():
    for raw, xs, ys, ref in families():
        base = dict(x=ref[0], y=ref[1], ft=GBWS[1])
        options = [dict(x=x, y=y, ft=ft) for x, y, ft in itertools.product(xs, ys, GBWS)]
        require(options.count(base) == 1, "reference outside factorial")
        builds = {f"v{i:03d}": z for i, z in enumerate(options) if z != base}
        yield dict(spec=raw, reference=base, builds=builds)


class P:
    """Tiny exact polynomial, coefficients in increasing order of s."""

    def __init__(self, *c):
        c = list(map(F, c))
        while len(c) > 1 and not c[-1]:
            c.pop()
        self.v = tuple(c)

    def __add__(self, b):
        if not isinstance(b, P):
            b = P(b)
        return P(*(x + y for x, y in itertools.zip_longest(self.v, b.v, fillvalue=0)))

    __radd__ = __add__

    def __mul__(self, b):
        if not isinstance(b, P):
            b = P(b)
        out = [0] * (len(self.v) + len(b.v) - 1)
        for i, x in enumerate(self.v):
            for j, y in enumerate(b.v):
                out[i + j] += x * y
        return P(*out)

    __rmul__ = __mul__

    def __sub__(self, b):
        return self + (-1 * b)


def stability(den):
    # Routh array with no singular rows. Test every closed-loop pole,
    # including a pole that might disappear on numerator cancellation.
    row = list(reversed(den))
    a, b = row[::2], row[1::2]
    if len(b) < len(a):
        b.append(0)
    column = [a[0], b[0]]
    while len(column) < len(row):
        require(b[0], "zero Routh pivot")
        c = [(b[0] * a[i] - a[0] * b[i]) / b[0] for i in range(1, len(a))] + [F(0)]
        column.append(c[0])
        a, b = b, c
    require(all(v > 0 for v in column), "closed-loop stability test failed")
    return [str(v) for v in column]


def response(name, k):
    x, y = F(str(k["x"])), F(str(k["y"]))
    s = P(0, 1)
    D = 1 + s * (F(GAIN, k["ft"]) / TAU)
    A = GAIN
    if name in ("sklow", "skhigh"):
        if name == "sklow":
            series = P(F(1, 2200))
            feedback, ground = s * (x * NANO), s * (y * NANO)
        else:
            series = s * (10 * NANO)
            feedback, ground = P(1 / x), P(1 / y)
        numerator = A * series * series
        determinant = (2 * series + feedback) * (series + ground) - series * series
        denominator = (D + A) * determinant - A * feedback * series
    elif name == "shelf":
        incoming, outgoing = [P(F(1, 10000)) + s * (v * NANO) for v in (x, y)]
        numerator = -A * incoming
        denominator = D * (incoming + outgoing) + A * outgoing
    else:
        require(name in ("mfb", "cancel"), "unknown filter")
        g1, g2, g3 = F(1, 10000), 1 / y, F(1, 20000)
        c = s * (x * NANO)
        numerator = -A * c * g1
        denominator = (g1 + g2 + 2 * c) * (D * c + g3 * (D + A)) + (A * c - D * c) * c
        if name == "cancel":
            numerator = -A * (denominator + numerator)
            denominator = (A + 3 * D) * denominator
    proof = stability(denominator.v)
    num, den = primitive(numerator.v, denominator.v)
    p, q = primitive(magnitude(num), magnitude(den))
    return Response(0, num, den, p, q), proof


def voltage(r, h):
    x = 1j * math.tau * h
    return poly(r.numerator, x) / poly(r.denominator, x)


def parts(name, k):
    """Stamp a single-pole open-loop amplifier followed by a unity output buffer."""
    x, y, ft = float(k["x"]), float(k["y"]), k["ft"]
    lines = ["Nullbench active filters, AC analysis only", "VINPUT in 0 DC 0 AC 1"]

    def amplifier(n, pos, neg, out):
        lines.extend(
            [
                f"EOL{n} d{n} 0 {pos} {neg} {GAIN}",
                f"RP{n} d{n} p{n} 1000",
                f"CP{n} p{n} 0 {GAIN / (math.tau * ft * 1000):.17e}",
                f"EBUF{n} {out} 0 p{n} 0 1",
            ]
        )

    if name in ("sklow", "skhigh"):
        if name == "sklow":
            lines += ["R1 in a 2200", "R2 a b 2200", f"C1 a out {x:g}n", f"C2 b 0 {y:g}n"]
        else:
            lines += ["C1 in a 10n", "C2 a b 10n", f"R1 a out {x:g}", f"R2 b 0 {y:g}"]
        amplifier(1, "b", "out", "out")
    elif name == "shelf":
        lines += ["R1 in m 10k", "R2 m out 10k", f"C1 in m {x:g}n", f"C2 m out {y:g}n"]
        amplifier(1, "0", "m", "out")
    else:
        require(name in ("mfb", "cancel"), "unknown filter")
        output = "mid" if name == "cancel" else "out"
        lines += [
            "R1 in a 10k",
            f"R2 a 0 {y:g}",
            f"R3 m {output} 20k",
            f"C1 a {output} {x:g}n",
            f"C2 a m {x:g}n",
        ]
        amplifier(1, "0", "m", output)
        if name == "cancel":
            lines += ["R4 in sumx 10k", "R5 mid sumx 10k", "R6 sumx out 10k"]
            amplifier(2, "0", "sumx", "out")
    lines += ["RLOAD out 0 100k", "CLOAD out 0 30p"]
    return lines


def control_check():
    for raw, _, _, reference in families():
        s = Spec.parse(raw)
        model, h = response(s.name, dict(x=reference[0], y=reference[1], ft=GBWS[1]))
        table = atlas(s, model)["ranges"]
        print(s.name, "order", len(h) - 1, "quick", table["quick"], flush=True)
        print([round(abs(voltage(model, t.hz)), 5) for t in s.legacy], flush=True)


if __name__ == "__main__":
    control_check()
