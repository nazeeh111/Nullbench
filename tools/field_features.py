"""Reduce held recordings to ordinal evidence for a sequential agent benchmark.

No measured column, device identifier from a field service, date or waveform
is part of the public play data. The source series codes remain for audit.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from statistics import median

from nullbench.model import digest, read, require
from tools import field_cold, field_impedance
from tools.field_pair import BASE, TOLERANCE, Projection, capacity_flags, first_run
from tools.field_source import ROOT, lock, publish, sha


def bucket(x, unit, maximum):
    """Sign-preserving outward bin in integer units."""
    require(unit > 0, "missing scale")
    size = min(maximum, (abs(x) + unit - 1) // unit)
    return -size if x < 0 else size


def margins(model, rows):
    rule = Projection(**model["projection"])
    values = [rule.read(v) for v in rows]
    zero = median(values[:BASE])
    offset = model["threshold"] + model["guard"]
    return [bucket((s - zero - offset) * 10, model["guard"], 999) for s in values]


def reduce_case(model, rows, uah, cycle):
    require(len(rows) == len(uah) == len(cycle), "unequal histories")
    ref, _ = capacity_flags(uah)
    require(ref > TOLERANCE, "unusable reference")
    # One bin is half a percentage point of the guarded starting reference.
    cap = [
        bucket(200 * (5 * (c + TOLERANCE) - 4 * (ref - TOLERANCE)), 5 * (ref - TOLERANCE), 100)
        for c in uah
    ]
    data = [margins(model[k], rows) for k in ("fast", "separation")]
    return [
        [data[0][i], data[1][i], cap[i], int(cycle[i] == cycle[i - 1] + 1)]
        for i in range(BASE, len(uah))
    ]


def compile_cases(path):
    lock(field_impedance.fingerprint(), "pair")
    lock(field_cold.fingerprint(), "cold")
    models = read(ROOT / "pair/pilot.json")["plans"]
    records = []
    for study, group, source in (
        ("pair", "CA", field_impedance.Spectra(path)),
        ("cold", "CB", field_cold.Cold(path)),
    ):
        discovery = read(ROOT / study / "discovery.json")
        result = read(ROOT / study / "verification.json")
        require(result["discovery"] == digest(discovery), "unknown alert history")
        for item, truth in zip(discovery["alerts"], result["results"], strict=True):
            cell = item["cell"]
            e, c, y = [source.get(n + cell + ".txt") for n in ("EIS_", "cap_", "cyc_")]
            require(
                sha(e) == item["file"]
                and [sha(c), sha(y)] == truth["measurements"]
                and cell == truth["cell"],
                "wrong trace",
            )
            rows = reduce_case(
                models,
                field_impedance.observations(e),
                field_impedance.capacities(c),
                field_impedance.order(y),
            )
            for j, k in enumerate(("fast", "separation")):
                first = first_run([r[j] > 0 for r in rows])
                at = first + BASE if first is not None else None
                require(at == item["predictions"][k]["at"], "alarm changed after binning")
            records.append(dict(cell=cell, group=group, margins=rows))
    return dict(format="nullbench-field-ordinal/1", rules=digest(models), series=records)


def run(folder, path, check):
    data = compile_cases(path)
    publish(folder / "episodes.json", data, check)
    print(digest(data), len(data["series"]), sum(len(s["margins"]) for s in data["series"]))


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
