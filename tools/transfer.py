"""Secondary transfer study on actual sampled networks. No interpolation of readings."""

from __future__ import annotations

import argparse
from cmath import rect
from dataclasses import dataclass
from math import pi
from pathlib import Path

from nullbench.agent import POLICIES, Reading, propose
from nullbench.diverse import choose
from nullbench.model import Band, Recipe, Tone, read, require, save
from nullbench.rf import evaluate_network, grade, touchstone

from .freeze import verify


@dataclass(frozen=True)
class Menu:
    """Scale the frequency coordinate into integer bins for the frozen policy.

    Every archived frequency costs one retrieval. The policy sees forward
    transmission. Reverse transmission is withheld by the grading harness.
    """

    bands: tuple
    recipes: tuple

    def key(self, t):
        return (1, -t.hz)

    def cost(self, t):
        return 1

    def band(self, h):
        return next(b for b in self.bands if b.lo <= h <= b.hi)


def episode(samples, contract, policy, seed):
    rows = [r for r in samples if any(b["lo"] <= r["hz"] <= b["hi"] for b in contract["bands"])]
    # Choose a scale solely from the stimulus axis. No gains are used.
    scale = 10 ** max(0, len(str(max(r["hz"] for r in rows))) - 5)

    def key(f):
        return round(f / scale)

    bybin = {key(r["hz"]): r for r in rows}
    require(len(bybin) == len(rows), "alias on the frequency axis")
    guard = contract["guard_db"]

    def amp(db):
        return 10 ** (db / 20)

    def band(r):
        return next(b for b in contract["bands"] if b["lo"] <= r["hz"] <= b["hi"])

    ranges = []
    margins = []
    for b in contract["bands"]:
        bins = [h for h, r in bybin.items() if band(r) == b]
        ranges.append(
            Band(b["label"], min(bins), max(bins), amp(b["minimum_db"]), amp(b["maximum_db"]))
        )
        margins.append(amp(b["maximum_db"]) * (amp(guard) - 1))
    s = Menu(tuple(ranges), (Recipe("sweep", max(1e-5, min(margins)), 1),))
    acquired = []

    def measure(h):
        r = bybin[h]
        t = Tone(h, "sweep")
        z = rect(amp(r["s21_db"]), r["s21_degrees"] * pi / 180)
        acquired.append(Reading(t, z.real, z.imag, abs(z) * (amp(guard) - 1)))
        return grade(r, band(r), guard)

    for f in contract["legacy_hz"]:
        require(measure(key(f))["decision"] == "pass", "legacy did not pass")
    path = []
    for step in range(8):
        if policy == "diverse":
            chosen = choose(s, tuple(bybin), tuple(acquired), step)
            requested = Tone(chosen, "sweep") if chosen is not None else None
        else:
            requested = propose(s, tuple(acquired), 8 - step, step, policy, seed)
        if requested is None:
            break
        available = [
            h
            for h in bybin
            if s.band(h) == s.band(requested.hz) and all(x.tone.hz != h for x in acquired)
        ]
        if not available:
            break
        h = min(available, key=lambda f: (abs(requested.hz - f), f))
        obs = measure(h)
        path.append(
            {"requested_bin": requested.hz, "retrieved_hz": obs["hz"], "decision": obs["decision"]}
        )
        if obs["decision"] == "fail":
            return dict(found=True, path=path, scale=scale)
    return dict(found=False, path=path, scale=scale)


def run(out):
    lock = verify()
    root = Path("bench/archives/rf")
    families = {}
    for name, c in read(root / "contracts.json").items():
        rows = touchstone(root / c["file"])
        expected = evaluate_network(rows, c)
        policies = {
            p: [
                episode(rows, c, p, i)
                for i in (lock["random_baseline_seeds"] if p == "random" else [17])
            ]
            for p in (*POLICIES, "diverse")
        }
        families[name] = {"target": expected["status"], "agents": policies}
        print(
            name,
            expected["status"],
            [(n, sum(r["found"] for r in runs)) for n, runs in policies.items()],
        )
    save(
        out / "rf-transfer.json",
        {
            "format": "nullbench-rf-transfer/1",
            "families": families,
            "protocol": "Retrospective. Query nearest unpurchased recorded tone in the requested band. One retrieval per experiment. Reverse channel reserved for grading.",
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("results"))
    run(parser.parse_args().out)
