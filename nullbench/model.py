"""Contract and independent voltage-domain solver. No external dependencies."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate field")
    return d


def decode(raw):
    def invalid(x):
        raise ValueError(f"non-finite number {x}")

    return json.loads(raw, object_pairs_hook=_unique, parse_constant=invalid)


def read(path):
    return decode(Path(path).read_bytes())


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")


def number(x, lo=0, hi=1e12):
    require(type(x) in (int, float) and lo <= x <= hi, f"expected number in [{lo},{hi}]")
    return x


def slug(x):
    require(isinstance(x, str) and re.fullmatch("[a-z][a-z0-9_-]{0,47}", x), "invalid identifier")
    return x


def circuit(parts):
    """Validate the entire primitive netlist before any simulation or export."""
    require(isinstance(parts, list) and 1 <= len(parts) <= 18, "expected 1 to 18 branches")
    nodes, names = set(), set()
    limits = {"C": (1e-15, 1), "R": (0.001, 1e10), "L": (1e-12, 1e3)}
    for p in parts:
        require(isinstance(p, list) and len(p) == 4, "expected [part, node, node, SI value]")
        name, a, b, v = p
        require(
            isinstance(name, str) and re.fullmatch("[RLC][0-9]{1,5}", name) and name not in names,
            "invalid or repeated part",
        )
        require(
            a != b
            and all(
                isinstance(n, str) and (n == "0" or re.fullmatch("[a-z][a-z0-9]{0,11}", n))
                for n in [a, b]
            ),
            "invalid nodes",
        )
        number(v, *limits[name[0]])
        names.add(name)
        nodes.update([a, b])
    require(
        {"in", "out", "0"} <= nodes and len(nodes) <= 12,
        "expected in, out, 0 and at most 12 total nodes",
    )
    seen = {"in"}
    for _ in nodes:
        for _, a, b, _ in parts:
            if a in seen or b in seen:
                seen.update([a, b])
    require(nodes == seen, "disconnected circuit")
    return parts


@dataclass(frozen=True)
class Band:
    label: str
    lo: int
    hi: int
    minimum: float
    maximum: float

    def __post_init__(self):
        slug(self.label)
        require(
            type(self.lo) is int and type(self.hi) is int and 100 <= self.lo <= self.hi <= 100000,
            "100 to 100000 Hz, integer endpoints",
        )
        number(self.minimum, 0, 20)
        number(self.maximum, 0, 20)
        require(self.minimum < self.maximum, "empty gain range")

    def margin(self, gain):
        return min(gain - self.minimum, self.maximum - gain)


@dataclass(frozen=True)
class Recipe:
    name: str
    guard: float
    records: int

    def __post_init__(self):
        slug(self.name)
        number(self.guard, 0.00001, 0.2)
        require(type(self.records) is int and 1 <= self.records <= 12, "invalid record count")


@dataclass(frozen=True, order=True)
class Tone:
    hz: int
    recipe: str

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class Spec:
    name: str
    title: str
    bands: tuple[Band, ...]
    legacy: tuple[Tone, ...]
    recipes: tuple[Recipe, ...]
    settle_cycles: int
    fixed_us: int
    transfer_us: int

    @classmethod
    def parse(cls, data):
        require(
            data.keys()
            == {
                "name",
                "title",
                "bands",
                "legacy",
                "recipes",
                "settle_cycles",
                "fixed_us",
                "transfer_us",
            },
            "unexpected or missing contract field",
        )
        name = slug(data["name"])
        require(type(data["title"]) is str and 0 < len(data["title"]) <= 180, "invalid title")
        bands = tuple(Band(**b) for b in data["bands"])
        require(
            1 <= len(bands) <= 12 and len({b.label for b in bands}) == len(bands),
            "repeated or missing bands",
        )
        require(
            all(a.hi < b.lo for a, b in zip(bands, bands[1:])), "bands must be sorted and disjoint"
        )
        recipes = tuple(Recipe(**r) for r in data["recipes"])
        require(
            1 <= len(recipes) <= 4 and len({r.name for r in recipes}) == len(recipes), "bad recipes"
        )
        legacy = tuple(Tone(**t) for t in data["legacy"])
        require(
            1 <= len(legacy) <= 64 and len(set(legacy)) == len(legacy),
            "expected unique legacy tests",
        )
        for k, cap in [
            ("settle_cycles", 1000),
            ("fixed_us", 10_000_000),
            ("transfer_us", 10_000_000),
        ]:
            require(type(data[k]) is int and 1 <= data[k] <= cap, "invalid cost model")
        obj = cls(
            name,
            data["title"],
            bands,
            legacy,
            recipes,
            data["settle_cycles"],
            data["fixed_us"],
            data["transfer_us"],
        )
        for t in legacy:
            obj.cost(t)
        return obj

    def band(self, hz):
        require(type(hz) is int, "integer Hz required")
        for b in self.bands:
            if b.lo <= hz <= b.hi:
                return b
        raise ValueError("frequency outside specification")

    def recipe(self, name):
        for r in self.recipes:
            if name == r.name:
                return r
        raise ValueError("unknown recipe")

    def cost(self, tone):
        self.band(tone.hz)
        r = self.recipe(tone.recipe)
        # Fixed set-up, settling, and two complete buffer times per acquisition.
        # The decimation and each term are non-increasing in frequency.
        h = tone.hz
        return (
            self.fixed_us
            + (self.settle_cycles * 1_000_000 + h - 1) // h
            + r.records * (self.transfer_us + (32768 * decimation(h) + 124) // 125)
        )

    def key(self, tone):
        return self.cost(tone), -tone.hz, tone.recipe

    @property
    def size(self):
        return sum(b.hi - b.lo + 1 for b in self.bands) * len(self.recipes)

    def describe(self, t):
        b = self.band(t.hz)
        return dict(
            **t.to_dict(),
            cost_us=self.cost(t),
            guard=self.recipe(t.recipe).guard,
            band=b.label,
            minimum=b.minimum,
            maximum=b.maximum,
        )


def decimation(hz):
    """Smallest power of two giving at least 12 cycles in 16384 samples."""
    require(type(hz) is int and 100 <= hz <= 100000, "frequency outside fixture")
    d = 1
    while 16384 * d * hz < 12 * 125_000_000:
        d *= 2
    return d


def decision(band, gain, guard):
    number(gain, 0, 1e12)
    number(guard, 0, 1e6)
    # Physical magnitude cannot be negative. A zero lower limit is vacuous.
    lo = max(0, gain - guard)
    hi = gain + guard
    if lo > band.maximum or hi < band.minimum:
        return "fail"
    if lo >= band.minimum and hi <= band.maximum:
        return "pass"
    return "uncertain"


def load_case(data):
    require(
        data.keys() == {"format", "spec", "reference", "builds"}
        and data["format"] == "nullbench/1",
        "bad case format",
    )
    s = Spec.parse(data["spec"])
    ref = circuit(data["reference"])
    builds = data["builds"]
    require(
        type(builds) is dict and 1 <= len(builds) <= 256 and "reference" not in builds,
        "invalid build set",
    )
    for name, net in builds.items():
        slug(name)
        circuit(net)
    return s, ref, builds


def solve(a, b):
    """Solve a small dense complex system with scaled partial pivoting."""
    n = len(b)
    m = [list(row) + [v] for row, v in zip(a, b)]
    scale = [max(map(abs, r[:-1])) for r in m]
    require(min(scale) > 0, "zero row")
    for k in range(n):
        i = max(range(k, n), key=lambda i: abs(m[i][k]) / scale[i])
        require(abs(m[i][k]) > 1e-14 * scale[i], "singular or ill-conditioned system")
        m[i], m[k] = m[k], m[i]
        scale[i], scale[k] = scale[k], scale[i]
        for i in range(k + 1, n):
            c = m[i][k] / m[k][k]
            if c:
                for j in range(k + 1, n + 1):
                    m[i][j] -= c * m[k][j]
    x = [0] * n
    for i in reversed(range(n)):
        x[i] = (m[i][-1] - sum(m[i][j] * x[j] for j in range(i + 1, n))) / m[i][i]
    require(all(math.isfinite(abs(z)) for z in x), "non-finite solution")
    return x


def voltage(net, hz):
    """Independent nodal analysis. Input clamped to one volt, output includes load."""
    nodes = sorted({p for _, a, b, _ in net for p in [a, b]} - {"in", "0"})
    idx = {n: i for i, n in enumerate(nodes)}
    w = 2j * math.pi * hz
    a = [[0j] * len(nodes) for _ in nodes]
    b = [0j] * len(nodes)
    for name, u, v, x in net:
        y = 1 / x if name[0] == "R" else w * x if name[0] == "C" else 1 / (w * x)
        for n, p in ((u, v), (v, u)):
            if n not in idx:
                continue
            k = idx[n]
            a[k][k] += y
            if p == "in":
                b[k] += y
            elif p != "0":
                a[k][idx[p]] -= y
    return solve(a, b)[idx["out"]]


def observe(s, net, t):
    gain = abs(voltage(net, t.hz))
    r = s.recipe(t.recipe)
    b = s.band(t.hz)
    return {**s.describe(t), "gain": gain, "verdict": decision(b, gain, r.guard)}


def spice(net, tones):
    circuit(net)
    lines = ["Nullbench passive AC replay", "Vin in 0 DC 0 AC 1"]
    lines += [f"{n} {a} {b} {x:.17e}" for n, a, b, x in net]
    lines += [".control", "set noaskquit", "set numdgt=15"]
    for h in sorted({t.hz for t in tones}):
        decimation(h)
        lines.extend([f"ac lin 1 {h} {h}", "print frequency vm(out)"])
    return "\n".join(lines + ["quit", ".endc", ".end", ""])
