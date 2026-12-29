"""Follow two subsequent component batches through a persistent acceptance history."""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
from random import Random

from nullbench.journal import initial, inspect, strengthen
from nullbench.model import digest, read, require, save
from nullbench.plan import compile_plan
from nullbench.search import analyze, replay


def batches():
    original = read("examples/ridge.json")
    yield original
    # Shuffle once before computing any response. Both later batches use
    # a new inductance as well as alternative C and R values.
    seed = Random(421823)
    choices = list(
        product(
            [0.0047, 0.0068, 0.0082, 0.012, 0.015, 0.018, 0.022],
            [3.3e-9, 3.9e-9, 4.7e-9, 6.8e-9, 8.2e-9, 10e-9, 15e-9, 22e-9],
            [56, 120, 180, 270, 330, 1000, 3300],
        )
    )
    seed.shuffle(choices)
    for batch in (choices[:40], choices[40:80]):
        variants = {}
        for inductance, capacitance, damping in batch:
            net = deepcopy(original["reference"])
            for branch in net:
                branch[3] = {"L1": inductance, "C1": capacitance, "R3": damping}.get(
                    branch[0], branch[3]
                )
            variants["d" + digest(net)[:12]] = net
        yield {**original, "builds": variants}


def evaluate(data, suite):
    return {k: replay(data, suite, net)["verdict"] for k, net in data["builds"].items()}


def run(out):
    dest = out / "evolution"
    dest.mkdir(parents=True, exist_ok=True)
    history = dest / "history"
    current = inspect(history, deep=True)
    records = []
    prior = None
    cache = []
    for n, data in enumerate(batches(), 1):
        if prior is None:
            prior = initial(data)
        report = analyze(data)
        before = evaluate(data, prior)
        positives = {k for k, row in report["builds"].items() if row["status"] == "counterexample"}
        escapes = sorted(k for k in positives if before[k] == "pass")
        require(escapes, "batch without a new escaping design")
        if current and n <= current["generation"]:
            receipt = read(history / f"{n:08d}.json")
            require(receipt["data"] == data, "existing evolution has different inputs")
        else:
            applied = strengthen(history, data)
            require(applied["changed"], "missing extension")
            receipt = inspect(history, expected=applied["head"])
        suite = receipt["suite"]
        require(receipt["generation"] == n and receipt["targets"] == escapes, "bad generation")
        require(suite["added"][: len(prior["added"])] == prior["added"], "lost regression")
        require(
            not any(k in old["builds"] for k in data["builds"] for old, _, _ in cache),
            "duplicate variant",
        )
        cache.append((data, positives, before))
        caught = set()
        for old, _, _ in cache:
            decisions = evaluate(old, suite)
            require(replay(old, suite, old["reference"])["verdict"] == "pass", "lost control")
            caught.update(k for k, v in decisions.items() if v == "fail")
        require(
            all(k in caught for r in records for k in r["newly_caught"]), "previous miss resurfaced"
        )
        require(all(k in caught for k in escapes), "new miss survived upgrade")
        each = Counter(before[k] for k in positives)
        after = evaluate(data, suite)
        records.append(
            {
                "generation": n,
                "input": digest(data),
                "head": receipt["id"],
                "builds": len(data["builds"]),
                "original_positives": len(positives),
                "already_caught": each["fail"],
                "existing_overlap": each["uncertain"],
                "newly_caught": escapes,
                "new_probes": len(suite["added"]) - len(prior["added"]),
                "added_to_date": len(suite["added"]),
                "post_failures": sum(after[k] == "fail" for k in positives),
                "post_overlaps": sum(after[k] == "uncertain" for k in positives),
                "remaining_passes": sum(after[k] == "pass" for k in positives),
            }
        )
        print(
            n,
            len(data["builds"]),
            "positives",
            len(positives),
            "already",
            each["fail"],
            "escaped",
            len(escapes),
            "added",
            records[-1]["new_probes"],
            flush=True,
        )
        save(dest / f"round-{n}.plan.json", compile_plan(data, suite))
        prior = suite
    require(current is None or current["generation"] <= len(records), "unexpected extra generation")
    final = inspect(history, expected=records[-1]["head"])
    require(final["suite"] == prior, "save did not persist")
    save(dest / "suite.json", prior)
    save(dest / "trajectory.json", records)
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("results"))
    run(parser.parse_args().out)
