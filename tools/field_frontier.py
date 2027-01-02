"""Reconstruct the entire two-tone price frontier independently on the calibration cell."""

from __future__ import annotations

import argparse
from fractions import Fraction
from itertools import combinations
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_impedance import Spectra, capacities, observations
from tools.field_pair import GRID
from tools.field_source import ROOT, publish


def features(rows, i, j, axis, sign):
    # Independent scaled form, with 25 microohms per observed component.
    denom = GRID[i]
    coeff = GRID[j] if axis else denom
    offset = 33 * axis
    num = [sign * (sample[j + offset] * denom - sample[i + offset] * coeff) for sample in rows]
    base = sorted(num[:5])[2]
    return [v - base for v in num], 50000 * (denom + coeff)


def table(rows, cap):
    base = sorted(cap[:5])[2]
    flags = [5 * (v + 20000) < 4 * (base - 20000) for v in cap]
    start = next(j for j in range(5, len(cap) - 2) if all(flags[j : j + 3]))
    stop = min(start + 30, len(cap) - 4)
    require(all(flags[start : stop + 4]), "unstable pilot")
    cases = []
    for i, j in combinations(range(33), 2):
        price = Fraction(3000000000, GRID[i]) + Fraction(3000000000, GRID[j])
        rules = []
        for axis in (0, 1):
            for sign in (-1, 1):
                curve, radius = features(rows[: stop + 1], i, j, axis, sign)
                highest = max(0, *curve[:start])
                clearance = highest + 2 * radius
                gaps = [
                    min(triplet) - clearance
                    for triplet in zip(
                        curve[start : stop - 1],
                        curve[start + 1 : stop],
                        curve[start + 2 : stop + 1],
                        strict=True,
                    )
                ]
                at = next((n + start + 2 for n, x in enumerate(gaps) if x > 0), None)
                rules.append(dict(axis=axis, sign=sign, at=at, slack=max(gaps)))
        winner = max(rules, key=lambda r: (r["slack"], -r["at"] if r["at"] is not None else 0))
        cases.append(
            dict(
                high=i,
                low=j,
                us=[price.numerator, price.denominator],
                feasible=sum(r["slack"] > 0 for r in rules),
                **winner,
            )
        )
    return sorted(cases, key=lambda c: (Fraction(*c["us"]), c["high"], c["low"]))


def audit(table_rows, pilot):
    require(
        len(table_rows) == 528
        and {(v["high"], v["low"]) for v in table_rows} == set(combinations(range(33), 2)),
        "incomplete frequency menu",
    )
    for row in table_rows:
        price = sum(Fraction(3000000000, GRID[j]) for j in (row["high"], row["low"]))
        require(
            Fraction(*row["us"]) == price
            and type(row["feasible"]) is int
            and 0 <= row["feasible"] <= 4
            and (row["slack"] > 0) == (row["at"] is not None) == bool(row["feasible"]),
            "inconsistent pair",
        )
    require(sum(r["feasible"] for r in table_rows) == pilot["feasible"], "feasible rule count")
    eligible = [r for r in table_rows if r["feasible"]]
    fast = min(Fraction(*r["us"]) for r in eligible)
    require(
        sum(Fraction(*r["us"]) < fast for r in table_rows) == pilot["cheaper_pairs"],
        "wrong price rank",
    )
    best = max(Fraction(r["slack"], GRID[r["high"]]) for r in eligible)
    for name, plan in pilot["plans"].items():
        spec = plan["projection"]
        row = next(r for r in table_rows if (r["high"], r["low"]) == (spec["high"], spec["low"]))
        require(
            plan["per_scan_us"] == row["us"]
            and plan["at"] == row["at"]
            and plan["gap"] == row["slack"]
            and spec["axis"] == ("quadrature" if row["axis"] else "real")
            and spec["sign"] == row["sign"],
            "other frontier winner",
        )
        require(
            Fraction(*row["us"]) == fast
            if name == "fast"
            else Fraction(row["slack"], GRID[row["high"]]) == best,
            "dominated proposal",
        )


def run(folder, path, check=False):
    a = Spectra(path)
    pilot = read(ROOT / "pair/pilot.json")
    rows = table(observations(a.get("EIS_CA1.txt")), capacities(a.get("cap_CA1.txt")))
    audit(rows, pilot)
    data = dict(format="nullbench-field-frontier/1", pilot=digest(pilot), menu=rows)
    publish(folder / "pair/frontier.json", data, check)
    print(digest(data), len(rows))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    opts = p.parse_args()
    run(opts.root, opts.from_dir, opts.check)


if __name__ == "__main__":
    main()
