"""Frozen blind-interface stress study for Loadline on new passive circuit graphs.

Inputs visible to the planner are exactly those of the offline application.
Cases, withheld circuits, price oracles and ngspice are evaluation-side only.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

from nullbench.model import Tone, circuit, digest, read, require, voltage
from nullbench.storage import put_once
from tools.evaluate import topology
from tools.load_cases import demo_spec, loaded, retention, sample, scale, series, truth
from tools.load_plan import (
    MILLION,
    ROLES,
    order,
    parse,
    plan,
    target,
    timing,
    validate_evidence,
)
from tools.load_scout import suggest
from tools.load_seek import FORMAT, seek
from tools.trace_audit import external

LOCK = Path("bench/load-lock.json")
ROOT = Path("output/loadline")
PILOT = 483710
TEST = 836420
COUNT = 32
H = [6500, 10300, 18600, 29200]
TASKS = ("control", "series", "scale", "edge", "single", "twin", "coarse", "drift")
MODULES = ("geometry", "closure", "plan", "seek", "scout", "cases", "trial")


def fingerprint():
    paths = [f"tools/load_{name}.py" for name in MODULES]
    paths += [
        "docs/LOAD-PROTOCOL.md",
        "nullbench/model.py",
        "tools/trace_audit.py",
        "tools/evaluate.py",
    ]
    return dict(
        format="nullbench-load-trial/1",
        files={p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths},
    )


def lock():
    value = read(LOCK)
    require(value == fingerprint(), "different trial protocol")
    return digest(value)


def rng(*items):
    return random.Random(int(digest(list(items))[:16], 16))


def earlier():
    archive = {read(p)["graph"] for p in Path("output/trace/circuits").glob("*-reference.json")}
    archive.update(topology(read(p)["reference"]) for p in Path("bench/specs").glob("*/*.json"))
    require(len(archive) >= 22, "missing historical graphs")
    return archive


def graph(seed, i, attempt):
    g = rng(seed, "parent", i, attempt)
    r = g.randint(260, 640)
    s = g.randint(290, 620)
    net = [["R1", "in", "out", r], ["R2", "out", "0", s]]
    # With the source shorted, two fixed conductive paths to ground
    # bound |Zout| across ALL frequencies, including bridge resonances.
    cap = math.ceil(r * s / (r + s))
    nodes = ["in", *(f"u{k}" for k in range(2 + i % 3)), "out"]

    def add(kind, a, b):
        x = {
            "R": g.randint(680, 5200),
            "C": g.randint(1200, 85000) * 1e-12,
            "L": g.randint(250, 9000) * 1e-6,
        }[kind]
        net.append([kind + str(len(net) + 1), a, b, x])

    for j, (a, b) in enumerate(zip(nodes, nodes[1:])):
        add("R" if j == 0 or b == "out" else g.choice("RRCL"), a, b)
    add(g.choice("RC"), g.choice(nodes[1:-1]), "0")
    possible = list(itertools.combinations(nodes + ["0"], 2))
    g.shuffle(possible)
    while len(net) < 9 + i % 3:
        a, b = possible.pop()
        if a not in nodes[1:-1] and b not in nodes[1:-1]:
            continue
        add(g.choice("RCL"), a, b)
    return circuit(net), cap


def dc_ok(net):
    """ngspice computes a DC operating point before AC analysis.

    Require a DC reference for every node and exclude an ideal inductor loop,
    including loops through the zero-volt input source.
    """
    roots = {k: k for _, a, b, _ in net for k in (a, b)}

    def connect(a, b):
        left, right = roots[a], roots[b]
        if left == right:
            return False
        for k, x in roots.items():
            if x == left:
                roots[k] = right
        return True

    connect("in", "0")
    for name, a, b, _ in net:
        if name.startswith("L") and not connect(a, b):
            return False
    for name, a, b, _ in net:
        if name.startswith("R"):
            connect(a, b)
    return len(set(roots.values())) == 1


def parents(seed, count):
    excluded = earlier()
    if seed != PILOT:
        excluded.update(code for _, _, code in parents(PILOT, 4))
    for i in range(count):
        for j in range(200):
            net, cap = graph(seed, i, j)
            code = topology(net)
            if code in excluded or not dc_ok(net):
                continue
            try:
                values = [abs(voltage(net, h)) for h in H]
            except ValueError:
                continue
            if min(values) >= 0.25 and max(values) <= 0.77:
                excluded.add(code)
                yield net, cap, code
                break
        else:
            raise ValueError("no new graph")


def application(cap):
    spec = demo_spec()
    spec.update(
        unit="blind",
        hz=H,
        raw_min_ppm=145000,
        raw_max_ppm=915000,
        low_ohm=7 * cap,
        high_ohm=20 * cap,
        ppm=5000,
        a=dict(ohm=22 * cap, ppm=2),
        b=dict(ohm=67 * cap, ppm=2),
        check=dict(ohm=38 * cap, ppm=2),
    )
    spec["menu"] = [
        dict(ohm=f * cap, switch_us=t)
        for f, t in (
            (7, 1400),
            (20, 2400),
            (17, 3000),
            (15, 3600),
            (13, 4700),
            (11, 6500),
            (9, 8100),
        )
    ]
    domain = dict(
        format=FORMAT,
        low_hz=5000,
        high_hz=32000,
        control_cap_ohm=cap,
        min_parallel_ohm=cap,
        max_parallel_ohm=6 * cap,
    )
    return spec, domain


def episode(parent, seed, task):
    require(task in TASKS, "unknown task")
    net, cap, code = parent
    spec, domain = application(cap)
    draw = rng(seed, code, "variant")
    peaks = []

    def tank(base, h):
        peaks.append(h)
        r = cap * draw.uniform(2.8, 5.1)
        q = draw.uniform(10, 38)
        w = math.tau * h
        return series(base, [("R", r), ("L", r / (w * q)), ("C", q / (w * r))])

    if task in ("single", "twin", "coarse"):
        gaps = list(zip(H, H[1:]))
        draw.shuffle(gaps)

        def center(gap):
            a, b = gap
            return round(a * (b / a) ** draw.uniform(0.2, 0.8))

        dut = tank(net, center(gaps[0]))
        if task == "twin":
            dut = tank(dut, center(gaps[1]))
    elif task == "scale":
        dut = scale(net, draw.uniform(2.1, 3.65))
    elif task in ("series", "drift", "edge"):
        factor = draw.uniform(0.14, 0.56) if task == "edge" else draw.uniform(1.45, 3.0)
        dut = series(net, [("R", factor * cap)])
    else:
        dut = net
    pair = dict(dut=dut, control=net)
    resolution = {
        "control": 3e-6,
        "series": 1e-5,
        "scale": 1e-5,
        "edge": 3e-6,
        "single": 8e-7,
        "twin": 8e-7,
        "coarse": 1.6e-5,
        "drift": 1e-5,
    }[task]

    def calibration(h, k):
        g = rng(seed, code, "fixture", h, k)
        return complex(g.uniform(0.74, 1.06), g.uniform(-0.14, 0.14)), complex(
            g.uniform(-0.025, 0.13), g.uniform(-0.045, 0.045)
        )

    def perturb(h, k, state, r, rad):
        g = rng(seed, code, "perturb", h, k, state)
        x = g.uniform(-0.52, 0.52)
        y = g.uniform(-0.52, 0.52)
        change = 0.004j if task == "drift" and state == "check" and k == "dut" and h == H[2] else 0j
        return (
            r * (1 + spec[state]["ppm"] * 1e-6 * g.uniform(-0.95, 0.95)) if r else None,
            complex(x, y) * rad + change,
        )

    def measure(tones):
        local = {**spec, "hz": tones}
        raw = sample(local, pair, calibration, perturb=perturb, radius=resolution)
        return parse(local, raw), raw

    return measure, domain, pair, peaks


def test_action(spec, pair, action):
    r = next(v for v in spec["recipes"] if v["id"] == action["recipe"])
    obs = truth(spec, pair, action["hz"], action["ohm"])
    return obs["control"] > float(target(spec, r, "control")) and obs["dut"] < float(
        target(spec, r, "dut")
    )


def oracle(case, pair):
    """Independent direct solves at both adverse resistor limits on every priced setting."""
    spec = case.spec
    rows = []
    predictions = {"plug_in": [], "ignore_leak": []}
    for h in spec["hz"]:
        zs = {}
        for role in ROLES:
            o, a, b = map(complex, case.triple(h, role).m)
            r, s = spec["a"]["ohm"], spec["b"]["ohm"]
            zs[role] = {"plug_in": (s - r) * (o - a) / (b - a) - s, "ignore_leak": r * (o / a - 1)}
        for m in spec["menu"]:
            resistance = m["ohm"]
            exact = truth(spec, pair, h, resistance)
            for recipe in spec["recipes"]:
                row = dict(hz=h, recipe=recipe["id"], ohm=resistance, **timing(spec, h, recipe, m))
                lo = float(target(spec, recipe, "dut"))
                hi = float(target(spec, recipe, "control"))
                if exact["control"] > hi and exact["dut"] < lo:
                    rows.append(row)
                for method in predictions:

                    def guess(k):
                        r = resistance * (1 + (1 if k == "dut" else -1) * spec["ppm"] / MILLION)
                        return abs(r / (r + zs[k][method]))

                    if guess("control") > hi and guess("dut") < lo:
                        predictions[method].append(row)
    compare = {}
    for method, v in predictions.items():
        compare[method] = (
            ("correct" if test_action(spec, pair, min(v, key=order)) else "wrong")
            if v
            else "abstain"
        )
    return (min(rows, key=order)["cost_us"] if rows else None), compare


def assess(case, pair, report, *, diagnostic_only=False):
    validate_evidence(case, report, frontiers=False, diagnostic_only=diagnostic_only)
    for v in report["offers"]:
        if v["status"] == "proved":
            require(test_action(case.spec, pair, v), "incorrect proof on withheld circuit")
    if report["action"]:
        require(test_action(case.spec, pair, report["action"]), "missed paired rejection")


def choose_at(measure, choice, pair):
    if choice is None:
        return "abstain", None
    extra, _ = measure([choice])
    report = plan(extra, frontiers=False, diagnostic_only=True)
    assess(extra, pair, report, diagnostic_only=True)
    return report["status"], report["action"]


def evaluate(parent, seed, task):
    measure, domain, pair, peaks = episode(parent, seed, task)
    case, _ = measure(H)
    spec = case.spec
    report = plan(case, frontiers=False)
    assess(case, pair, report)
    result = dict(
        case=case.identity(),
        fixed=report["status"],
        price=report["price"],
        action=report["action"],
        proof=digest(report),
    )
    actions = []
    if report["action"]:
        actions.append(report["action"])
    if report["status"] != "legacy-hold" and task != "drift":
        result["oracle"], result["comparisons"] = oracle(case, pair)
    if task == "drift":
        require(report["status"] in ("legacy-hold", "fixture-hold", "unresolved"), "drift escaped")
    if task in ("single", "coarse", "twin", "control"):
        forecast = seek(case, domain)
        selected = forecast["action"]
        if selected:
            ok = test_action(spec, pair, selected)
            if task != "twin":
                require(ok, "wrong conditional prediction")
            result["forecast_correct"] = ok
            actions.append(selected)
        result.update(forecast=forecast["status"], conditional=selected)
        next_h = suggest(case, domain)
        for strategy, h in (
            ("scout", next_h["hz"] if next_h else None),
            ("gap", round(math.sqrt(H[1] * H[2]))),
        ):
            if report["status"] == "legacy-hold":
                h = None
            status, action = choose_at(measure, h, pair)
            result[strategy] = dict(hz=h, outcome=status, action=action)
            if action:
                actions.append(action)
        if peaks:
            result["violation_at_injected_center"] = any(
                retention(pair["dut"], f, spec["low_ohm"]) < spec["minimum_ppm"] / MILLION
                for f in peaks
            )
            result["sampled_pass"] = all(
                retention(pair["dut"], f, spec["low_ohm"] * (1 - spec["ppm"] / MILLION))
                >= spec["minimum_ppm"] / MILLION
                for f in H
            )
    # A forecast that happens to transfer to a two-mode network lies outside
    # the proof model. Grade it separately, including wrong predictions.
    if task == "twin" and result.get("conditional"):
        result["model_misspecified"] = True
    return result, pair, spec, actions


def decks(key, spec, pair, actions):
    tones = sorted(set(H + [v["hz"] for v in actions]))
    for role, net in pair.items():
        acc = defaultdict(set)
        for r in [None, *(spec[t]["ohm"] for t in ("a", "b", "check"))]:
            acc[r].update(tones)
        for v in actions:
            r = v["ohm"] * (1 + (1 if role == "dut" else -1) * spec["ppm"] / MILLION)
            acc[r].add(v["hz"])
        for r, values in acc.items():
            yield (key, role, r), (loaded(net, r), [Tone(h, "quick") for h in values])


def tally(rows):
    def count(items):
        return dict(sorted(Counter(items).items()))

    d = dict(
        episodes=len(rows),
        fixed=count(v["fixed"] for v in rows),
        direct_success=sum(v["action"] is not None for v in rows),
        minimum_proved=sum(bool(v["action"] and v["action"]["minimum_proved"]) for v in rows),
        eligible=sum("oracle" in v for v in rows),
        direct_oracle=sum(bool(v.get("oracle")) for v in rows),
        matched_oracle=sum(
            bool(v["action"] and v["action"]["cost_us"] == v["oracle"]) for v in rows
        ),
    )
    if d["eligible"]:
        for mode in ("plug_in", "ignore_leak"):
            d[mode] = count(v["comparisons"][mode] for v in rows if "comparisons" in v)
    if "forecast" in rows[0]:
        d["forecast"] = count(v["forecast"] for v in rows)
        d["forecast_valid"] = sum(v.get("forecast_correct", False) for v in rows)
        d["forecast_wrong"] = sum(v.get("forecast_correct", True) is False for v in rows)
        for mode in ("gap", "scout"):
            d[mode] = count(v[mode]["outcome"] for v in rows)
        if "sampled_pass" in rows[0]:
            hidden = [
                v
                for v in rows
                if v["sampled_pass"] and v["violation_at_injected_center"] and "oracle" in v
            ]
            d["between_tones"] = len(hidden)
            d["between_recovered"] = sum(v["scout"]["outcome"] == "ready" for v in hidden)
            d["between_gap"] = sum(v["gap"]["outcome"] == "ready" for v in hidden)
    return d


def trial(seed, count, engine=None):
    groups = defaultdict(list)
    results = []
    comparisons = {}
    for i, parent in enumerate(parents(seed, count)):
        records = {}
        for task in TASKS:
            row, pair, spec, actions = evaluate(parent, seed, task)
            records[task] = row
            groups[task].append(row)
            if engine:
                comparisons.update(decks((i, task), spec, pair, actions))
        print(f"graph {i + 1}/{count}", flush=True)
        results.append(dict(graph=parent[2], conditions=records))
    study = dict(
        seed=seed,
        protocol=lock() if seed == TEST else "pilot",
        graphs=results,
        totals={k: tally(rows) for k, rows in groups.items()},
    )
    if engine:
        study["spice"] = external(engine, comparisons)
    return study


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", action="store_true")
    p.add_argument("--ngspice", type=Path)
    p.add_argument("--write", type=Path)
    args = p.parse_args()
    if not args.pilot:
        lock()
    result = trial(PILOT if args.pilot else TEST, 4 if args.pilot else COUNT, args.ngspice)
    if args.write:
        put_once(args.write, (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    elif not args.pilot:
        saved = read(ROOT / "graphs.json")
        if args.ngspice:
            old = saved.pop("spice")
            new = result.pop("spice")
            require(
                old["points"] == new["points"] and old["decks"] == new["decks"],
                "missing simulation",
            )
        else:
            saved.pop("spice")
        require(digest(result) == digest(saved), "trial results changed")
    print(json.dumps(result["totals"], sort_keys=True))


if __name__ == "__main__":
    main()
