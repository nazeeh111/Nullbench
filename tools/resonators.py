"""A reproducible lower bound on any blind policy under bounded complex error."""

from __future__ import annotations

import argparse
import math
import random
import sys
from fractions import Fraction as F
from pathlib import Path

from nullbench.agent import POLICIES, Reading, Session
from nullbench.app import communicate
from nullbench.forest import TAU
from nullbench.model import (
    Tone,
    digest,
    load_case,
    require,
    save,
    voltage,
)
from nullbench.search import analyze
from tools.development import contract

COUNT = 32
RADIUS = 410
FEED = 2200
L = 220


def problem(seed):
    rng = random.Random(seed)
    spec = contract(
        "motional",
        "Narrow shunt resonators",
        [("read", 1000, 44000, 0.93, 1.04)],
        [1000, 4500, 42000, 44000],
    )
    ref = [
        ["R1", "in", "out", FEED],
        ["R2", "out", "0", 100000],
        ["C2", "out", "0", 3e-12],
        ["R99", "out", "0", 1e6],
        ["C99", "out", "0", 40e-12],
    ]
    hidden = {}
    centers = {}
    for i in range(COUNT):
        h = 9000 + i * 1000 + rng.randrange(141)
        c = float(f"{1 / ((math.tau * h) ** 2 * L):.14g}")
        net = ref + [["L1", "out", "x", L], ["C1", "x", "y", c], ["R3", "y", "0", 2200]]
        label = "r" + digest(net)[:11]
        hidden[label] = net
        centers[label] = h
    return {"format": "nullbench/1", "spec": spec, "reference": ref, "builds": hidden}, centers


def masked_oracle(s, ref, net, center):
    def acquire(t):
        guard = s.recipe(t.recipe).guard
        true = voltage(net, t.hz)
        response = true if abs(t.hz - center) < RADIUS else voltage(ref, t.hz)
        require(abs(true - response) <= guard, "common transcript outside measurement guard")
        return Reading(t, response.real, response.imag, guard)

    return acquire


def evidence(seed):
    data, centers = problem(seed)
    s, ref, nets = load_case(data)
    report = analyze(data)
    sorted_h = sorted(centers.values())
    require(
        len(sorted_h) == COUNT and min(b - a for a, b in zip(sorted_h, sorted_h[1:])) > 2 * RADIUS,
        "overlapping windows",
    )
    require(
        all(abs(h - t.hz) > RADIUS for h in sorted_h for t in s.legacy), "legacy leaked a center"
    )
    floor = F(str(min(r.guard for r in s.recipes)))
    require(
        all(v == "pass" for rows in report["control"]["ranges"].values() for _, _, v in rows),
        "common transcript can trigger a failure",
    )
    bounds = {}
    for name, h in centers.items():
        net = nets[name]
        cap = F(str(next(v for n, a, b, v in net if n == "C1")))

        def react(hz, cap=cap):
            return TAU * hz * L - 1 / (TAU * hz * cap)

        lo, hi = react(h - RADIUS), react(h + RADIUS)
        require(lo < 0 < hi, "resonance not bracketed")
        bound = F(FEED) / min(-lo, hi)
        require(bound < floor, "outside-window design distinguishable")
        item = report["builds"][name]
        require(item["status"] == "counterexample", "resonance not decisive")
        require(
            abs(voltage(net, h)) + 2 * max(r.guard for r in s.recipes) < s.bands[0].minimum,
            "center not decisive",
        )
        failures = [
            (a, b) for rr in item["proof"]["ranges"].values() for a, b, v in rr if v == "fail"
        ]
        require(all(h - RADIUS < a <= b < h + RADIUS for a, b in failures), "overlapping failure")
        bounds[name] = {
            "center_hz": h,
            "outside_error_bound": float(bound),
            "quick_width_hz": sum(
                b - a + 1 for a, b, v in item["proof"]["ranges"]["quick"] if v == "fail"
            ),
            "center_gain": abs(voltage(net, h)),
            "minimum": item["witness"],
        }
    require(len(report["suite"]["added"]) == COUNT, "unexpected cover")
    tests = {}
    for policy in POLICIES:
        samples = []
        for name, net in nets.items():
            session = Session(s, masked_oracle(s, ref, net, centers[name]))
            session.run(policy, 17)
            samples.append(
                {
                    "case": name,
                    "outcome": session.outcome,
                    "path": [v.tone.hz for v in session.readings[len(s.legacy) :]],
                }
            )
        count = sum(row["outcome"] == "witness" for row in samples)
        require(count <= 8, "policy exceeded the information bound")
        tests[policy] = {"hits": count, "runs": samples}
    # A policy with the public candidate list (but no target ID) attains
    # the upper bound by visiting exactly eight distinct centers.
    schedule = [Tone(h, "quick") for h in sorted_h[:8]]
    require(
        sum(s.cost(t) for t in schedule) <= 3_000_000, "constructive schedule outside time budget"
    )
    attained = []
    for name, net in nets.items():
        run = Session(s, masked_oracle(s, ref, net, centers[name]))
        for t in schedule:
            if run.outcome != "open":
                break
            run.step(t)
        if run.outcome == "witness":
            attained.append(name)
    require(len(attained) == 8, "constructive policy does not attain bound")
    return dict(
        informed_schedule=[t.to_dict() for t in schedule],
        informed_hits=attained,
        format="nullbench-resonators/1",
        seed=seed,
        inputs=digest(data),
        radius_hz=RADIUS,
        hypothesis_count=COUNT,
        worst_case_cap=8 / COUNT,
        designs=bounds,
        policies=tests,
        suite=report["suite"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=200372)
    p.add_argument("--out", type=Path, default=Path("results"))
    p.add_argument("--episode", type=int, help="index of the hidden case, 0-31")
    p.add_argument("--case", type=Path, help="save the complete case for offline analysis")
    args = p.parse_args()
    data, centers = problem(args.seed)
    if args.episode is not None:
        require(0 <= args.episode < COUNT, "invalid episode")
        s, ref, nets = load_case(data)
        name = sorted(nets)[args.episode]
        communicate(
            Session(s, masked_oracle(s, ref, nets[name], centers[name])), sys.stdin, sys.stdout
        )
    else:
        if args.case:
            require(not args.case.exists(), "choose a new case file")
            save(args.case, data)
        r = evidence(args.seed)
        save(args.out / "resonators.json", r)
        print("Reachable hits", {p: x["hits"] for p, x in r["policies"].items()})
        print(
            "Maximum error outside each exclusive window",
            max(d["outside_error_bound"] for d in r["designs"].values()),
        )
