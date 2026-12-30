"""Can the same static I/Q correction suppress the image at every frequency?

Choose one additional frequency on a manufacturer's measured network, then
transfer it to independent raw NanoVNA measurements of the same splitter model.
The 40 dB requirement belongs to a hypothetical receiver using the splitter.
"""

from __future__ import annotations

import argparse
import cmath
import hashlib
import json
import math
from dataclasses import dataclass
from fractions import Fraction as Q
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

from nullbench.model import digest, read, require
from nullbench.storage import put_once
from tools.load_geometry import C, lower, upper

CATALOG = "bench/load-splitter.json"
LOCK = "bench/load-iq-lock.json"
FORECAST = Path("output/loadline/iq-choice.json")
RECEIPT = Path("output/loadline/iq-transfer.json")
ROOT = "doc/source/examples/metrology/data_MiniCircuits_splitter/"
REV = "280c1eed543b533537c0e7e7d3aba9b43590dee3"
VENDOR = "MiniCircuits_ZX10Q-2-19-S+___Plus25degC.s4p"
FIRST, LAST = 1200, 1800
BAND = range(FIRST, LAST + 1)
PAIRS = {
    "input": ("21", "31"),
    "output": ("12", "13"),
    "isolated": ("24", "34"),
    "reverse": ("42", "43"),
}
EVALUATE = (0, 1000, 2000, 5000, 10000)
RADIUS = 2000
LIMIT = Q(1, 100)
GRID = 10**10


def encode(v):
    return (json.dumps(v, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def fingerprint():
    files = [
        CATALOG,
        "docs/LOAD-IQ-PROTOCOL.md",
        "tools/load_iq.py",
        "tools/load_geometry.py",
        str(FORECAST),
    ]
    return dict(
        format="nullbench-iq-protocol/1",
        files={p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in files},
    )


def lock():
    current = read(LOCK)
    require(current == fingerprint(), "I/Q protocol changed")
    return digest(current)


def member(name, root):
    meta = read(CATALOG)
    require(
        meta["rev"] == REV
        and meta["prefix"] == ROOT
        and name in meta["files"]
        and Path(name).name == name,
        "unknown splitter member",
    )
    pin = meta["files"][name]
    size = pin["size"]
    require(1 < size < 900000, "unexpected file size")
    if root is None:
        url = (
            "https://raw.githubusercontent.com/scikit-rf/scikit-rf/"
            + REV
            + "/"
            + ROOT
            + quote(name)
        )
        with urlopen(url, timeout=60) as src:
            raw = src.read(size + 1)
    else:
        path = Path(root) / name
        require(
            path.is_file() and not path.is_symlink() and path.stat().st_size == size, "wrong file"
        )
        raw = path.read_bytes()
    require(
        len(raw) == size
        and hashlib.sha1(b"blob " + str(size).encode() + b"\0" + raw).hexdigest() == pin["blob"],
        "different splitter data " + name,
    )
    return raw


def fields(blob, header):
    seen = False
    for line in blob.decode("latin1").splitlines():
        s = line.split("!")[0].strip()
        if not s:
            continue
        if s.startswith("#"):
            row = s.upper().split()
            require(
                not seen
                and row[:5] == ["#", header[0], "S", header[1], "R"]
                and len(row) == 6
                and float(row[5]) == 50,
                "unexpected Touchstone convention",
            )
            seen = True
        else:
            values = list(map(float, s.split()))
            require(seen and all(map(math.isfinite, values)), "bad Touchstone values")
            yield values


def manufacturer(root):
    values = [v for row in fields(member(VENDOR, root), ("MHZ", "DB")) for v in row]
    require(len(values) == 1591 * 33, "unexpected reference length")
    waves = {k: {} for k in {p for pair in PAIRS.values() for p in pair}}
    for j in range(0, len(values), 33):
        f = values[j]
        if f not in BAND:
            continue
        for ports, out in waves.items():
            i, k = map(int, ports)
            index = j + 1 + 2 * ((i - 1) * 4 + k - 1)
            gain, phase = values[index : index + 2]
            require(f not in out, "duplicate frequency")
            out[int(f)] = cmath.rect(10 ** (gain / 20), math.radians(phase))
    require(all(list(v) == list(BAND) for v in waves.values()), "missing reference values")
    return waves


def receiver(name, root):
    result = {}
    count = 0
    for i, row in enumerate(fields(member(name, root), ("HZ", "RI")), 1):
        require(len(row) == 9 and row[0] == i * 1e6 and not any(row[5:]), "not forward-only data")
        count += 1
        if i in BAND:
            result[i] = complex(*row[1:3]), complex(*row[3:5])
    require(count == 4400 and list(result) == list(BAND), "missing measured sample")
    return result


@dataclass(frozen=True)
class ErrorBox:
    direct: complex
    reflect: complex
    source: complex
    load: complex
    transmit: complex

    def incoming(self, s11, s21):
        x = (s11 - self.direct) / self.reflect
        a = 1 + self.source * x
        return x / a, s21 / self.transmit / a

    def pair(self, forward, reverse):
        # Reflection and transmission corrected for source errors.
        p, q = self.incoming(*forward)
        u, v = self.incoming(*reverse)
        k = self.load
        den = 1 - k * k * q * v
        return q * (1 - k * u) / den, v * (1 - k * p) / den


def calibration(rows):
    short, opened, load, thru = rows
    d = load[0]
    a, b = opened[0] - d, short[0] - d
    s = (a + b) / (a - b)
    r = a * (1 - s)
    t = thru[0] - d
    k = t / (r + s * t)
    return ErrorBox(d, r, s, k, thru[1] * (1 - s * k))


def alternative(cal, forward, reverse):
    """Independent two-excitation wave solution with a projective standard fit."""
    from nullbench.model import solve

    # Fit m=(A*x+B)/(C*x+1) instead of inserting the SOL solution.
    w = [v[0] for v in cal[:3]]
    a, b, c = solve([[x, 1, -x * m] for x, m in zip([-1, 1, 0], w)], w)
    mr, mt = cal[3]
    match = (mr - b) / (a - c * mr)
    tracking = mt * (1 + c * match)

    def waves(m):
        reflected = (m[0] - b) / (a - b * c)
        incident = 1 - c * reflected
        transmitted = m[1] / tracking
        return incident, reflected, match * transmitted, transmitted

    i, o, j, p = waves(forward)
    t, u, v, z = waves(reverse)
    drive = [[i, j], [v, t]]
    # Rows are outgoing port 1 and port 2 respectively.
    return solve(drive, [p, u])[0], solve(drive, [o, z])[1]


def bench(root):
    cal = [receiver(f"cal_{label}_raw.s2p", root) for label in ("short", "open", "match", "thru")]
    waves = {}
    worst = 0.0
    for pair in ("21", "31", "24", "34"):
        aft = pair[::-1]
        fwd = receiver("dut_raw_" + pair + ".s2p", root)
        rev = receiver("dut_raw_" + aft + ".s2p", root)
        waves[pair], waves[aft] = {}, {}
        for h in BAND:
            standards = [x[h] for x in cal]
            a = calibration(standards).pair(fwd[h], rev[h])
            b = alternative(standards, fwd[h], rev[h])
            worst = max(worst, *(abs(v - w) for v, w in zip(a, b)))
            waves[pair][h], waves[aft][h] = a
    require(worst < 1e-10, "independent calibration solution disagrees")
    return waves, dict(complex_coefficients=len(waves) * len(BAND), disagreement_lt=1e-10)


def ratios(waves):
    def rounded(z):
        require(0.25 < abs(z) < 4 and math.isfinite(abs(z)), "weak or invalid transfer")
        return C(Q(round(z.real * GRID), GRID), Q(round(z.imag * GRID), GRID))

    return {
        label: {h: rounded(waves[a][h] / waves[b][h]) for h in BAND}
        for label, (a, b) in PAIRS.items()
    }


def radius(r, ppm):
    # Relative uncertainty in the complex ratio. Includes a grid unit for rounding.
    return upper(r.sq()) * Q(ppm, 1_000_000) + Q(1, GRID)


def image(r, c):
    return (r - c).bound() / lower((r + c).sq())


def bounds(r, c, ppm):
    e = radius(r, ppm)
    return (
        max(0, lower((r - c).sq()) - e) / ((r + c).bound() + e),
        ((r - c).bound() + e) / (lower((r + c).sq()) - e),
    )


def ceiling(a, b, ppm):
    """Lower bound on worst image under *any* fixed correction, in millionths.

    For every permissible pair of true complex ratios, at least one image
    must exceed the returned level. Uses only triangle inequalities and an
    exact test for disjoint Apollonius disks. No trim grid or phase unwrap.
    """
    e = radius(a, ppm) + radius(b, ppm)
    diff = lower((a - b).sq()) - e
    if diff <= 0:
        return 0
    total = a.bound() + b.bound() + e
    left, right = 0, 1_000_000
    while right - left > 1:
        k = (left + right) // 2
        if diff * (10**12 + k * k) > total * 2_000_000 * k:
            left = k
        else:
            right = k
    return left


def strength(r, h, ppm):
    return max(ceiling(r[h], r[e], ppm) for e in (FIRST, LAST))


def linear(r, h):
    return (r[FIRST] * (LAST - h) + r[LAST] * (h - FIRST)) / (LAST - FIRST)


def repair(r, h, k):
    # Interpolate the complex correction itself. Hardware realization is outside this replay.
    return linear(r, h) + (r[k] - linear(r, k)) * Q(
        (h - FIRST) * (h - LAST), (k - FIRST) * (k - LAST)
    )


def ppm_up(x):
    return math.ceil(x * 1_000_000)


def profile(r, c, ppm):
    states = []
    highest = 0
    actual = 0
    worst = None
    trace = []
    for h in BAND:
        y = c(h)
        lo, hi = bounds(r[h], y, ppm)
        mid = ppm_up(image(r[h], y))
        states.append("pass" if hi <= LIMIT else "fail" if lo > LIMIT else "open")
        highest = max(highest, ppm_up(hi))
        if mid > actual:
            actual, worst = mid, h
        if (h - FIRST) % 10 == 0:
            trace.append(mid)
    return dict(
        peak_mhz=worst,
        worst_ppm=actual,
        worst_upper_ppm=highest,
        trace_ppm=trace,
        counts={s: states.count(s) for s in ("pass", "fail", "open")},
    )


def evaluate(r, k, ppm):
    c = (r[FIRST] + r[LAST]) / 2
    edges = [ppm_up(bounds(r[h], c, ppm)[1]) for h in (FIRST, LAST)]
    at = math.floor(bounds(r[k], c, ppm)[0] * 1_000_000)
    forced = strength(r, k, ppm)
    accepted = max(edges) <= 10_000
    impossible = forced >= 10_000
    result = dict(
        end_upper_ppm=edges,
        accepted=accepted,
        probe_lower_ppm=at,
        static_floor_ppm=forced,
        rules_out_static=impossible,
        escape=accepted and at > 10000 and impossible,
    )
    if ppm == RADIUS:
        result.update(
            static=profile(r, lambda _: c, ppm),
            line=profile(r, lambda h: linear(r, h), ppm),
            repaired=profile(r, lambda h: repair(r, h, k), ppm),
        )
    return result


def score(waves, k):
    data = ratios(waves)
    reports = {}
    for ppm in EVALUATE:
        reports[str(ppm)] = {label: evaluate(row, k, ppm) for label, row in data.items()}
    return dict(
        format="nullbench-image-balance/1",
        setting_mhz=k,
        limit_ppm=10000,
        grid_mhz=[FIRST, LAST],
        radius_ppm=RADIUS,
        profiles=reports,
    )


def choose(root):
    base = manufacturer(root)
    response = ratios(base)
    # The port combinations share measurements. Select one test tone for all.
    scores = {
        h: min(strength(r, h, RADIUS) for r in response.values()) for h in range(FIRST + 1, LAST)
    }
    h = max(scores, key=lambda x: (scores[x], -x))
    return dict(candidates=len(scores), minimum_floor_ppm=scores[h], study=score(base, h))


def evaluate_heldout(root):
    version = lock()
    selection = read(FORECAST)
    require(digest(selection) == digest(choose(root)), "changed frequency selection")
    picked = selection["study"]["setting_mhz"]
    waves, stats = bench(root)
    return dict(
        protocol=version, selection=digest(selection), cross_check=stats, study=score(waves, picked)
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--download", action="store_true", help="read pinned data members into memory")
    g.add_argument("--from-dir", type=Path)
    p.add_argument("--choose", action="store_true", help="use only the manufacturer's measurement")
    p.add_argument("--write", type=Path, help="save a new write-once study instead of comparing")
    args = p.parse_args()
    result = choose(args.from_dir) if args.choose else evaluate_heldout(args.from_dir)
    if args.write:
        put_once(args.write, encode(result))
    else:
        require(
            digest(result) == digest(read(FORECAST if args.choose else RECEIPT)), "different result"
        )
    study = result["study"]
    print(f"New test at {study['setting_mhz']} MHz · 40 dB target")
    for label, r in study["profiles"][str(RADIUS)].items():
        print(
            label,
            "accepted",
            r["accepted"],
            "escape",
            r["escape"],
            "worst fixed",
            r["static"]["worst_ppm"],
            "all-trim floor",
            r["static_floor_ppm"],
            "corrected upper",
            r["repaired"]["worst_upper_ppm"],
        )


if __name__ == "__main__":
    main()
