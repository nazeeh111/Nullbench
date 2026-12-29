"""Reconcile nominal, equally priced, bounded-error and retained tests."""

from __future__ import annotations

import argparse
import csv
import io
import json
from collections import Counter
from pathlib import Path
from statistics import median

from nullbench.design import synthesize
from nullbench.model import decision, digest, load_case, read, require, voltage
from nullbench.storage import put_once
from tools.audit import price


def equally_priced(s, raw_spec, net, record):
    """Enumerate every price tie, without assuming a preferred end of a band."""
    optimum = record["witness"]["cost_us"]
    options = []
    for kind, pieces in record["proof"]["ranges"].items():
        guard = s.recipe(kind).guard
        for a, b, label in pieces:
            if label != "fail":
                continue
            for h in range(b, a - 1, -1):
                charge = price(raw_spec, h, kind)
                if charge > optimum:
                    break
                require(charge == optimum, "found a cheaper nominal test")
                g = abs(voltage(net, h))
                limit = s.band(h)
                clearance = max(limit.minimum - g, g - limit.maximum) - guard
                require(clearance > 0, "nominal witness touching limit")
                options.append((clearance, h, kind))
    require(options, "missing equal-price probes")
    return len(options), max(options)


def compare(data, base, strong, append):
    s, ref, nets = load_case(data)
    require(
        base["input_id"] == strong["input_id"] == append["input_id"] == digest(data),
        "case mismatch",
    )
    require(append["prior_id"] == digest(base["suite"]), "wrong adoption order")
    require(
        append["suite"]["added"][: len(base["suite"]["added"])] == base["suite"]["added"],
        "lost check",
    )
    require(
        set(strong["builds"]) == set(append["builds"]) | set(append["already_covered"]),
        "coverage missing",
    )
    require(set(append["builds"]).isdisjoint(append["already_covered"]), "double-counted coverage")
    for name, row in strong["builds"].items():
        record = base["builds"][name]
        w = record["witness"]
        net = nets[name]
        stronger = row.get("witness")
        h = w["hz"]
        g = abs(voltage(net, h))
        ctl = abs(voltage(ref, h))
        b = s.band(h)
        u = s.recipe(w["recipe"]).guard
        count, (gap, alt, kind) = equally_priced(s, data["spec"], net, record)
        nominal_gap = max(b.minimum - g, g - b.maximum) - u
        require(gap >= nominal_gap - 1e-12, "missed nominal solution")
        if decision(b, g, 2 * u) != "fail":
            reason = "reading"
        elif decision(b, ctl, 2 * u) != "pass":
            reason = "control"
        elif h in (b.lo, b.hi):
            reason = "band_edge"
        elif not row["nominal_witness_robust"]:
            reason = "detuning"
        else:
            reason = "survives"
        require((reason == "survives") == row["nominal_witness_robust"], "robustness discrepancy")
        already = name in append["already_covered"]
        require(already == row["nominal_suite_catches"], "prior coverage discrepancy")
        if not already:
            require(append["builds"][name]["status"] == row["status"], "incremental status changed")
        require(not already or stronger, "additional coverage without proof")
        yield dict(
            family=s.name,
            design=name,
            nominal_hz=h,
            nominal_recipe=w["recipe"],
            nominal_us=w["cost_us"],
            nominal_gain=round(g, 11),
            nominal_clearance=round(nominal_gap, 11),
            first_limit=reason,
            tied_options=count,
            best_clearance_hz=alt,
            best_clearance_recipe=kind,
            best_clearance=round(gap, 11),
            status=row["status"],
            bounded_hz=stronger["hz"] if stronger else "",
            bounded_recipe=stronger["recipe"] if stronger else "",
            bounded_us=stronger["cost_us"] if stronger else "",
            premium_us=stronger["premium_us"] if stronger else "",
            robust_coverage="existing" if already else "added" if stronger else "unavailable",
        )


def derive(folder=Path("output"), baseline=Path("results")):
    rows = []
    for p in sorted(Path("bench/specs").glob("*/*.json")):
        rows.extend(
            compare(
                synthesize(read(p)),
                read(baseline / "cases" / p.name),
                read(folder / "reserve/cases" / p.name),
                read(folder / "extension/cases" / p.name),
            )
        )
    feasible = [r for r in rows if r["bounded_hz"] != ""]
    premiums = sorted(r["premium_us"] for r in feasible)
    summary = dict(
        format="nullbench-sensitivity/1",
        builds=len(rows),
        first_limitation=dict(Counter(r["first_limit"] for r in rows)),
        cheapest_ties=sum(r["tied_options"] > 1 for r in rows),
        better_clearance_same_cost=sum(r["best_clearance"] > r["nominal_clearance"] for r in rows),
        coverage=dict(Counter(r["robust_coverage"] for r in rows)),
        statuses=dict(Counter(r["status"] for r in rows)),
        priced=len(feasible),
        median_premium_us=median(premiums),
        total_premium_us=sum(premiums),
        max_premium_us=max(premiums),
        no_premium=premiums.count(0),
        changed_recipe=sum(r["nominal_recipe"] != r["bounded_recipe"] for r in feasible),
        up_to_one_percent=sum(r["premium_us"] * 100 <= r["nominal_us"] for r in feasible),
    )
    require(summary["builds"] == 355, "wrong count")
    content = io.StringIO()
    output = csv.DictWriter(content, fieldnames=list(rows[0]), lineterminator="\n")
    output.writeheader()
    output.writerows(rows)
    return summary, content.getvalue()


def run(folder, baseline=Path("results"), check=False):
    summary, table = derive(folder, baseline)
    paths = {
        "sensitivity.csv": table,
        "sensitivity.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
    }
    for name, text in paths.items():
        if check:
            require((folder / name).read_bytes() == text.encode(), f"mismatch {name}")
        else:
            put_once(folder / name, text.encode())
    print(summary)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("output"))
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.out, check=a.check)
