"""Reconcile the public evidence, schedules, model proofs and transfer counts."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from nullbench.batches import check_batch
from nullbench.model import digest, read, require
from nullbench.storage import put_once
from tools import closure, paired, population, portfolio, schedule, width
from tools.active_freeze import locked
from tools.branch_kit import members
from tools.covering import verify
from tools.package import safe
from tools.variation import as_ranges


def hashes():
    file = Path("SHA256SUMS")
    require(file.is_file() and not file.is_symlink(), "run in the source release with SHA256SUMS")
    names = set()
    for line in file.read_text().splitlines():
        value, sep, name = line.partition("  ")
        if name != ".gitignore":
            safe(name)
        p = Path(name)
        require(
            sep
            and name not in names
            and p.is_file()
            and not p.is_symlink()
            and p.resolve().is_relative_to(Path.cwd())
            and hashlib.sha256(p.read_bytes()).hexdigest() == value,
            "different or missing source " + name,
        )
        names.add(name)
    require(
        {
            "README.md",
            "tools/source_check.py",
            "nullbench/agent.py",
            "tools/showcase.py",
            "output/schedule/summary.json",
            "output/enumeration/index.csv",
        }
        <= names,
        "incomplete manifest",
    )
    print("Source checksums", len(names), flush=True)
    return len(names)


def plans(destination):
    require(not destination.is_symlink(), "invalid plan location")
    count = 0
    for name, raw in members():
        safe(name)
        path = destination / name
        require(path.resolve().is_relative_to(destination.resolve()), "unexpected output path")
        put_once(path, raw)
        if name.endswith(".plan.json"):
            count += 1
    print("Disarmed plans written", count, flush=True)


def portfolio_bounds():
    from nullbench.model import Spec

    summary = read("output/sequence/summary.json")
    for name, report in summary["families"].items():
        sub = Path("output/sequence") / name
        p = read(sub / "cover.json")
        data = read(sub / "case.json")
        require(
            digest(data) == p["case_id"] and digest(p) == report["proof_id"],
            "different tolerance proof",
        )
        s = Spec.parse(data["spec"])
        menu = {k: as_ranges(s, item["intervals"]) for k, item in p["support"].items()}
        require(
            verify(data["spec"], menu, menu, p["lower"]) == report["cost_us"],
            "different lower bound",
        )
        schedule, _, suite = check_batch(sub / "sequence-batches.json")
        require(
            digest(suite) == schedule["suite_id"] == digest(read(sub / "final.suite.json")),
            "different final suite",
        )
    print("Verified", len(summary["families"]), "sequence price bounds and fixed plans", flush=True)


def check(deep=False):
    hashes()
    locked()
    r = width.replay_aggregates()
    print(
        "ADC decisions from saved window totals",
        r["totals"],
        "sine",
        r["independent"]["after"],
        flush=True,
    )
    grid = population.run(check=True)
    rational = read("output/enumeration/polynomial-audit.json")
    require(
        rational["context"]["lock"] == grid["lock"]
        and rational["total"] == sum(grid["totals"].values()),
        "sweep belongs to another experiment",
    )
    for entry in population.inputs():
        name = entry["spec"]["name"]
        doc = population.load_grid(population.ROOT, entry)
        detail = rational["families"][name]
        require(
            digest(doc) == detail["grid_id"] == grid["families"][name]["grid_id"]
            and digest(doc["rows"]) == detail["intervals_id"],
            "different voltage classifications",
        )
        if deep:
            closure.family(population.ROOT, entry, True)
    final = closure.merge(population.ROOT, True)
    agents = paired.verify()
    for comparison in agents["comparisons"].values():
        for policy in ("rational", "edges"):
            grade = comparison[policy]
            require(
                grade["positive_trials"] == final["totals"]["targets"]
                and grade["control_trials"] == grid["totals"]["conforming_on_grid"],
                "contest and census populations differ",
            )
    portfolio_bounds()
    schedule.run(check=True)
    if deep:
        from tools.variation import family

        for entry in population.inputs():
            family(entry, check=True, full=True)
        portfolio.cohort(check=True)
    print("All public evidence checks passed. No hardware access.", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--deep",
        action="store_true",
        help="recompute all component certificates and all ten sequences",
    )
    p.add_argument(
        "--plans", type=Path, help="expand structural instrument cases to a new directory"
    )
    a = p.parse_args()
    check(a.deep)
    if a.plans:
        plans(a.plans)
