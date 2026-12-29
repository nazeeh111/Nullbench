"""Two published low-pass screens applied to independently generated RLC alternatives."""

from __future__ import annotations

import argparse
import cmath
import hashlib
import math
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

from nullbench.forest import Response
from nullbench.model import Spec, Tone, canonical, read, require, voltage
from nullbench.reserve import certify
from nullbench.storage import put_once

LOCK = Path("bench/crossing-lock.json")
ROOT = Path("output/crossing")
REFERENCE = [["R1", "in", "out", 1000], ["C1", "out", "0", 1e-7]]
DF = 10 ** (-3 / 20)
RULES = {
    "weaver": dict(lo=1, hi=1000000, points=100, bandwidth_hz_min=1580, bandwidth_hz_max=1605),
    "circuitci": dict(
        lo=10,
        hi=100000,
        points=20,
        reference_hz=1000,
        level_below_db=-1,
        phase_below_deg=-20,
        falling_db=-3,
        above_hz=1400,
    ),
}


def verify_locked():
    lock = read(LOCK)
    require(
        hashlib.sha256(Path("docs/CROSSING.md").read_bytes()).hexdigest() == lock["protocol"],
        "external screen changed",
    )
    return lock


def population():
    for j in range(300, 400):
        if 10 ** ((j + 1) / 100) > 1400:
            break
        center = 10 ** ((j + 0.5) / 100)
        for microhenry in (47, 68, 100, 150, 220, 330, 470):
            inductance = microhenry * 1e-6
            capacitance = 1 / (math.tau * center) ** 2 / inductance
            for r in (100, 150, 220, 330, 470, 680):
                key = f"p{j}-{microhenry}-{r}"
                yield (
                    key,
                    dict(
                        index=j,
                        resonance=center,
                        henry=inductance,
                        farad=capacitance,
                        parallel_ohm=r,
                        q=r / (math.tau * center * inductance),
                    ),
                )


def circuit(parameters):
    if not parameters:
        return REFERENCE
    return [
        ["R1", "j", "out", 1000],
        ["C1", "out", "0", 1e-7],
        ["R2", "in", "j", parameters["parallel_ohm"]],
        ["C2", "in", "j", parameters["farad"]],
        ["L1", "in", "j", parameters["henry"]],
    ]


def transfer(p, f):
    z = 1j * math.tau * f
    impedance = 0
    if p:
        impedance = 1 / (1 / p["parallel_ohm"] + z * p["farad"] + 1 / (z * p["henry"]))
    return 1 / (1 + z * 1e-7 * (1000 + impedance))


def axis(rule):
    n = round(math.log10(rule["hi"] / rule["lo"]) * rule["points"])
    return [rule["lo"] * 10 ** (i / rule["points"]) for i in range(n + 1)]


def screen(name, series):
    require(all(0 < a < b for (a, _), (b, _) in zip(series, series[1:])), "nonincreasing axis")
    target = abs(series[0][1]) / math.sqrt(2) if name == "weaver" else DF
    threshold = 20 * math.log10(target)
    crossed = None
    for (a, y), (b, v) in zip(series, series[1:]):
        if abs(y) > target >= abs(v):
            l = 20 * math.log10(abs(y))
            h = 20 * math.log10(abs(v))
            fraction = (threshold - l) / (h - l)
            crossed = 10 ** (math.log10(a) + fraction * (math.log10(b) - math.log10(a)))
            break
    require(crossed is not None, "missing crossing")
    estimate = round(crossed, 6)
    if name == "weaver":
        return dict(crossing_hz=estimate, passed=1580 <= estimate <= 1605)
    require(name == "circuitci", "unknown screen")
    point = min(series, key=lambda p: abs(p[0] - 1000))
    require(abs(point[0] - 1000) < 1e-6, "missing 1 kHz point")
    gain = 20 * math.log10(abs(point[1]))
    phase = math.degrees(cmath.phase(point[1]))
    return dict(
        crossing_hz=estimate,
        level_db=round(gain, 9),
        phase_deg=round(phase, 9),
        passed=gain < -1 and phase < -20 and crossed > 1400,
    )


def evaluate(p):
    return {n: screen(n, [(h, transfer(p, h)) for h in axis(rule)]) for n, rule in RULES.items()}


def menu():
    d = read("examples/spice/spec.json")
    # Pricing only. Neither this placeholder interval nor any recipe is used
    # to decide the original published screens.
    d["bands"] = [dict(label="probe", lo=100, hi=1399, minimum=0, maximum=2)]
    d["legacy"] = [dict(hz=1000, recipe="quick")]
    return Spec.parse(d)


def ordered(s):
    return sorted((Tone(f, r.name) for r in s.recipes for f in range(100, 1400)), key=s.key)


def choose(p, s, commands, robust):
    candidate = min(abs(transfer(p, 1)) / math.sqrt(2), DF)
    control = max(abs(transfer(None, 1)) / math.sqrt(2), DF)
    radius = int(robust)
    checks = 1 + radius
    factor = {r.name: r.guard * checks for r in s.recipes}
    possible = []
    best = None
    for t, charge in commands:
        if best is not None and charge > best:
            break
        if t.hz + radius >= 1400:
            continue
        u = factor[t.recipe]
        low = (
            min(
                min(candidate - abs(transfer(p, f)), abs(transfer(None, f)) - control)
                for f in range(t.hz - radius, t.hz + radius + 1)
            )
            - u
        )
        if low <= 0:
            continue
        if robust:
            # Conservative rounding on the two measured anchors.
            resp = Response.from_net(circuit(p))
            ref = Response.from_net(REFERENCE)
            below = tuple(-x for x in resp.above(F(str(candidate - u - 1e-13))))
            cond = [
                (resp.q, True),
                (ref.q, True),
                (below, True),
                (ref.above(F(str(control + u + 1e-13))), True),
            ]
            _, bad = certify(cond, t.hz - 1, t.hz + 1)
            if bad is not None:
                continue
        best = charge
        possible.append((low, t.hz, t.recipe))
    if not possible:
        return None
    gap, h, r = max(possible)
    return dict(
        hz=h,
        recipe=r,
        cost_us=best,
        guard=s.recipe(r).guard,
        integer_clearance=round(gap, 10),
        cheaper_excluded=sum(c < best for t, c in commands),
        tied_choices=len(possible),
    )


def discover():
    lock = verify_locked()
    s = menu()
    commands = [(t, s.cost(t)) for t in ordered(s)]
    records = {}
    ranking = []
    for key, p in population():
        sampled = evaluate(p)
        item = {"sampled": sampled, "parameters": p}
        state = "legacy_blocked"
        if all(x["passed"] for x in sampled.values()):
            item["nominal"] = choose(p, s, commands, False)
            item["bounded"] = choose(p, s, commands, True) if item["nominal"] else None
            if item["bounded"]:
                state = "bounded"
                gap = min(DF, abs(transfer(p, 1)) / math.sqrt(2)) - abs(transfer(p, p["resonance"]))
                ranking.append((p["q"], -gap, key))
            else:
                state = "nominal" if item["nominal"] else "no_joint_probe"
        item["state"] = state
        records[key] = item
    return dict(
        format="nullbench-grid-transfer/1",
        protocol=lock["protocol"],
        screens=RULES,
        population=len(records),
        records=records,
        nominal_control=evaluate(None),
        counts=dict(Counter(x["state"] for x in records.values())),
        selected=min(ranking)[2] if ranking else None,
    )


def crossing(p, rule, proven_point=None):
    """Bracket the earliest crossing, then exclude earlier frequencies analytically."""
    lo = RULES[rule]["lo"]
    threshold = DF if rule == "circuitci" else abs(transfer(p, 1)) / math.sqrt(2)
    hi = proven_point if p else 1800
    require(abs(transfer(p, lo)) > threshold > abs(transfer(p, hi)), "bad initial bracket")
    while hi - lo > 1e-5:
        mid = (lo + hi) / 2
        if abs(transfer(p, mid)) > threshold:
            lo = mid
        else:
            hi = mid
    node = circuit(p)
    response = Response.from_net(node)
    for f in (lo, hi):
        require(abs(transfer(p, f) - voltage(node, f)) < 1e-9, "voltage disagrees near crossing")
    bound = F(str(threshold + 1e-13))
    leaves, bad = certify(
        [(response.q, True), (response.above(bound), True)], RULES[rule]["lo"], F(str(lo))
    )
    require(
        bad is None and abs(voltage(node, hi)) < threshold - 1e-13, "first crossing not certified"
    )
    return {"lo_hz": lo, "hi_hz": hi, "threshold": threshold, "earlier_proof_leaves": leaves}


def patch(p, t, name):
    series = [(h, transfer(p, h)) for h in axis(RULES[name])]
    series.append((t["hz"], transfer(p, t["hz"])))
    return screen(name, sorted(series, key=lambda x: x[0]))


def study():
    result = discover()
    if result["selected"] is None:
        return result
    picked = result["records"][result["selected"]]
    p = picked["parameters"]
    details = {}
    for part, config in (("reference", None), ("candidate", p)):
        proof = {name: crossing(config, name, picked["bounded"]["hz"]) for name in RULES}
        amended = {}
        for request in ("bounded", "nominal"):
            t = picked[request]
            new = {k: patch(config, t, k) for k in RULES}
            require(
                all(d["passed"] == (part == "reference") for d in new.values()),
                "patch did not transfer",
            )
            amended[request] = new
        details[part] = dict(circuit=circuit(config), first=proof, after=amended)
    result["detail"] = details
    return result


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--out", type=Path, default=ROOT / "study.json")
    a.add_argument("--check", action="store_true")
    args = a.parse_args()
    result = study()
    if not args.check:
        put_once(args.out, (canonical(result) + "\n").encode())
    require(result == read(args.out), "study changed")
    print(result["population"], result["counts"], result["selected"])
    print(result["records"].get(result["selected"]))
    print(result.get("detail"))
