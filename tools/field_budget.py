"""Exact best upper bound at each post-screen current-sample budget."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_cell import records, screen
from tools.field_source import ROOT, Archive, publish
from tools.field_sparse import Contract, identify


def curve(event, readings, spec):
    """Derive sample weights by distributing interval widths to endpoints."""
    t = event.time
    weights = [0] * len(t)
    for j in range(event.start, len(t) - 1):
        width = t[j + 1] - t[j]
        weights[j] += width
        weights[j + 1] += width
    ceiling = spec.ceiling
    unknown = 2 * t[event.start] * ceiling
    improvements = []
    for j in range(event.start, len(t)):
        m = min(ceiling, readings[j] + spec.current_ua)
        if j > event.early:
            unknown += weights[j] * ceiling
            improvements.append((weights[j] * (ceiling - m), j))
        else:
            unknown += weights[j] * m
    bounds = [spec.upper(unknown)]
    purchase = []
    for reduction, k in sorted(improvements, key=lambda pair: (-pair[0], pair[1])):
        purchase.append(k)
        unknown -= reduction
        bounds.append(spec.upper(unknown))
    return bounds, purchase


def validate(bounds, first, criterion):
    require(
        len(bounds) == first["available"] + 1
        and bounds[0] == first["before_uah"]
        and all(0 < y <= x for x, y in zip(bounds, bounds[1:])),
        "invalid budget envelope",
    )
    best = next((j for j, value in enumerate(bounds) if value < criterion * 1000), None)
    require(
        (first["samples"] if first["reject"] else None) == best
        and bounds[first["samples"]] == first["upper_uah"],
        "wrong lower bound",
    )
    if first["samples"]:
        require(
            bounds[first["samples"] - 1] == first["best_shorter_uah"], "wrong cheaper alternative"
        )


def run(folder, path, check=False):
    archive = Archive("nasa", path)
    p = read(ROOT / "cell/prune.json")
    results = {}
    for item in p["cases"]:
        if not item["blocks"]:
            continue
        unit = item["cell"]
        entries = {}
        wanted = {r["first"]: r for r in item["blocks"]}
        for trace, _, _ in records(archive.get(unit + ".mat"), int(unit[1:])):
            if trace.sequence not in wanted:
                continue
            block = wanted[trace.sequence]
            spec = Contract(item["required_mah"], block["nominal_a"])
            obs = identify(trace, screen(trace), spec)
            require(obs is not None, "no event")
            values, order = curve(*obs, spec)
            first = block["trials"][0]
            validate(values, first, spec.limit_mah)
            require(sorted(order[: first["samples"]]) == first["selected"], "different mask")
            entries[str(trace.sequence)] = values
        require(len(entries) == len(wanted), "missing curve")
        results[unit] = entries
    result = dict(format="nullbench-field-budget/1", analysis=digest(p), curves=results)
    publish(folder / "cell/budget.json", result, check)
    print("frontiers", sum(len(m) for m in results.values()), digest(result))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--from-dir", type=Path)
    group.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    run(args.root, args.from_dir, args.check)


if __name__ == "__main__":
    main()
