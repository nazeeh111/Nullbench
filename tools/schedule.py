"""Co-optimize nominal coverage and all attainable single-command guarantees.

Two independent lower bounds control the price of a scheduled suite. Check a
minimum test bill and a minimum record count. Charge the compulsory repeats
in each 80-record batch. Publish only a schedule attaining both bounds.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from nullbench.batches import check_batch, describe, offering
from nullbench.model import Spec, Tone, canonical, digest, read, require
from nullbench.rp import MAX_RECORDS
from nullbench.storage import decision_table
from tools.audit import at
from tools.closure import final_grade, previous_cases
from tools.covering import optimize, verify
from tools.hunt import save_checked
from tools.population import ROOT as GRID
from tools.population import inputs, load_grid
from tools.variation import ROOT as VAR
from tools.variation import as_ranges, contains, single

ROOT = Path("output/schedule")


class RecordPrice:
    def __init__(self, s):
        self.spec = s
        self.recipes = s.recipes
        self.bands = s.bands

    def cost(self, t):
        return self.spec.recipe(t.recipe).records

    def key(self, t):
        return self.cost(t), -t.hz, t.recipe


def records_rename(obj, outbound):
    # Change units on disk so record counts are never mistaken for time.
    pairs = {"minimum_us": "minimum_records", "cost_us": "records"}
    if not outbound:
        pairs = {v: k for k, v in pairs.items()}
    if isinstance(obj, list):
        return [records_rename(v, outbound) for v in obj]
    if isinstance(obj, dict):
        return {pairs.get(k, k): records_rename(v, outbound) for k, v in obj.items()}
    return obj


def verify_records(spec, menu, proof, check):
    s = Spec.parse(spec)
    record_bound = (
        records_rename(read(proof), False) if check else optimize(RecordPrice(s), menu, menu)
    )
    count = verify(spec, menu, menu, record_bound, records=True)
    save_checked(proof, records_rename(record_bound, True), check)
    return count


def bound(spec, installed, least_count, least_time, batch):
    s = Spec.parse(spec)
    price = RecordPrice(s)
    originals = [Tone(**t) for t in installed["legacy"]]
    extras = [Tone(**t) for t in installed["added"]]
    initial = sum(price.cost(t) for t in originals)
    per_part = MAX_RECORDS - initial
    packed = sum(price.cost(t) for t in extras) + least_count
    require(per_part > 0, "cannot add a test")
    at_least = (packed + per_part - 1) // per_part
    initial_us = sum(s.cost(t) for t in originals)
    previous_us = sum(s.cost(t) for t in extras)
    required_us = at_least * initial_us + previous_us + least_time
    return dict(
        remaining_per_part=per_part,
        installed_records=packed - least_count,
        minimum_new_records=least_count,
        required_parts=at_least,
        actual_parts=len(batch["parts"]),
        lower_us=required_us,
        paid_us=batch["cost_us"],
        additional_us=least_time,
        initial_per_part_us=initial_us,
        installed_extra_us=previous_us,
    )


def one(d, root, check=False):
    s = Spec.parse(d["spec"])
    folder = root / s.name
    grid = load_grid(GRID, d)
    stamp = read(GRID / s.name / "prices.json")
    base = d["old"]
    robust = read(VAR / s.name / "summary.json")
    items = decision_table((VAR / s.name / "certificates.json.gz"))
    require(
        robust["grid_prices"] == digest(stamp)
        and stamp["grid_id"] == digest(grid)
        and robust["certificates"] == digest(items)
        and len(items) == stamp["targets"],
        "mixed tolerance table",
    )
    rows = grid["rows"]
    desired = {
        k: as_ranges(s, v["intervals"]) if v["witness"] else rows[k] for k, v in items.items()
    }
    proof_path = folder / "combined.cover.json"
    money = read(proof_path) if check else optimize(s, desired, desired)
    least = verify(d["spec"], desired, desired, money)
    minimum = verify_records(d["spec"], desired, folder / "records.cover.json", check)
    extra = money["tests"]
    ext = {**base, "added": base["added"] + extra}
    fixed = ext["legacy"] + ext["added"]
    qty = RecordPrice(s)
    actual = sum(qty.cost(Tone(**q)) for q in extra)
    require(actual >= minimum, "false record count")
    require(len(set(Tone(**v) for v in fixed)) == len(fixed), "duplicate purchases")
    require(all(at(grid["reference"], t) == "pass" for t in fixed), "control changed")
    statuses = Counter()
    for k, table in rows.items():
        from tools.population import classify

        grade = classify(base["legacy"] + base["added"], table)
        after = final_grade(table, fixed)
        require((grade == "counterexample") == (k in items), "wrong coverage target")
        if grade in ("counterexample", "initial_failure"):
            require(after == "fail", "lost a nominal detection")
        if grade == "conforming_on_grid":
            require(after == "pass", "lost a control")
        if k in items and items[k]["witness"]:
            require(any(contains(items[k], t) for t in extra), "lost a stronger test")
        statuses[grade + " to " + after] += 1
    listing = dict(offering(single(d, "control", d["reference"]), ext, "combined"))
    batch = listing["combined-batches.json"]
    proof = bound(d["spec"], base, minimum, least, batch)
    require(
        proof["required_parts"] == proof["actual_parts"] and proof["lower_us"] == proof["paid_us"],
        "price lower bound unattained",
    )
    save_checked(proof_path, money, check)
    save_checked(folder / "combined.suite.json", ext, check)
    for name, content in listing.items():
        save_checked(folder / name, content, check)
    summary = describe(*check_batch(folder / "combined-batches.json"))
    require(
        summary["suite_id"] == digest(ext) and summary["total_us"] == proof["paid_us"], "bad export"
    )
    alt = read(VAR / s.name / "extend-batches.json")
    keep = read(GRID / s.name / "joint-batches.json")
    nominal = read(GRID / s.name / "joint.suite.json")
    previous = read(VAR / s.name / "extend.suite.json")
    require(
        nominal["added"][: len(base["added"])] == base["added"]
        and previous["added"][: len(nominal["added"])] == nominal["added"]
        and previous["legacy"] == base["legacy"],
        "compared a different installed suite",
    )
    require(
        batch["cost_us"] <= alt["cost_us"] and least >= stamp["joint"]["new_us"],
        "invalid baselines",
    )
    out = dict(
        format="nullbench-schedule/1",
        family=s.name,
        source=digest(robust),
        case_id=digest(d),
        targets=len(items),
        strong=sum(bool(x["witness"]) for x in items.values()),
        proof=proof,
        prior_id=digest(base),
        suite_id=digest(ext),
        new_tests=len(extra),
        new_records=actual,
        recordings=summary["records"],
        cost=least,
        nominal_us=keep["cost_us"],
        sequential_us=alt["cost_us"],
        actual_us=proof["paid_us"],
        saved_us=alt["cost_us"] - proof["paid_us"],
        parts=summary["parts"],
        nominal_outcomes=dict(statuses),
        prior_catalogue=previous_cases(s, ext),
        bounds_id=digest(money),
        records_id=digest(read(folder / "records.cover.json")),
        schedule_id=digest(batch),
    )
    save_checked(folder / "summary.json", out, check)
    print(
        s.name,
        len(extra),
        actual,
        minimum,
        proof["actual_parts"],
        out["actual_us"],
        out["saved_us"],
        flush=True,
    )
    return out


def run(root=ROOT, check=False):
    items = {}
    stats = Counter()
    for d in inputs():
        row = one(d, root, check)
        items[row["family"]] = row
        stats.update({k: v for k, v in row.items() if type(v) is int})
    require(
        stats["targets"] == read(GRID / "summary.json")["totals"]["targets"]
        and stats["strong"] == read(VAR / "summary.json")["profiles"]["direct"]["eligible"],
        "wrong coverage population",
    )
    result = dict(format="nullbench-schedule-totals/1", totals=dict(stats), families=items)
    save_checked(root / "summary.json", result, check)
    print(canonical(dict(stats)), flush=True)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.out, a.check)
