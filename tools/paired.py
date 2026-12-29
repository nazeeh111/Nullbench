"""Audit the policy comparison from individual decisions, or replay one blind case.

The small CSV files store outcomes and charges, never readings or raw action logs.
The evaluator uses the separate circuit census to get the original eligibility.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
from collections import Counter
from pathlib import Path

from nullbench.agent import BUDGET_US, MAX_CALLS
from nullbench.model import canonical, decode, digest, read, require
from nullbench.sandbox import trial
from nullbench.storage import decision_table, put_once
from tools import branch_contest as host
from tools import population

ROOT = Path("output/derived/paired")
ORDER = tuple((m, a) for m in host.MODES for a in host.POLICIES)
HEADER = ["design"] + [
    f"{m}_{a}_{k}" for m, a in ORDER for k in ("decision", "purchases", "microseconds")
]
PROPOSALS = {"control_alarm", "verified", "not_robust", "legacy_mismatch"}
GRADES = PROPOSALS | {"exhausted", "legacy_blocked", "abstained"}


def compact(source=host.ROOT, target=ROOT):
    """Derive public per-design scores from an existing locally checked run."""
    for d in population.inputs():
        name = d["spec"]["name"]
        raw = gzip.decompress((source / f"{name}.jsonl.gz").read_bytes())
        receipt = read(source / f"{name}.json")
        require(hashlib.sha256(raw).hexdigest() == receipt["sha256"], "unverified episode file")
        values = {}
        for line in raw.splitlines():
            x = decode(line)
            pair = (x["mode"], x["agent"])
            key = (x["build"], pair)
            require(
                pair in ORDER
                and x["case"] == name
                and x["seed"] == host.SEED
                and key not in values,
                "different experiment or duplicate",
            )
            require((x["outcome"] == "witness") == (x["grade"] in PROPOSALS), "unsupported grade")
            values[key] = (x["grade"], x["calls"], x["spent_us"])
        stream = io.StringIO()
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER)
        for key in sorted(population.keyset(d)):
            writer.writerow([key] + [x for pair in ORDER for x in values.pop((key, pair))])
        require(not values, "unknown design")
        put_once(target / (name + ".csv"), stream.getvalue().encode())


def read_table(path, keys):
    reader = csv.reader(io.StringIO(path.read_text()), strict=True)
    require(next(reader, None) == HEADER, "incorrect score headings")
    rows = {}
    for cells in reader:
        require(len(cells) == len(HEADER), "malformed score row")
        k = cells[0]
        require(k in keys and k not in rows, "duplicate or unknown design")
        rows[k] = {}
        for j, pair in enumerate(ORDER):
            grade, calls, cost = cells[1 + 3 * j : 4 + 3 * j]
            n, us = int(calls), int(cost)
            require(
                grade in GRADES
                and str(n) == calls
                and str(us) == cost
                and 0 <= n <= MAX_CALLS
                and 0 <= us <= BUDGET_US
                and (us == 0) == (n == 0)
                and (grade not in PROPOSALS or n > 0)
                and (grade != "legacy_blocked" or n == 0),
                "invalid score or charge",
            )
            rows[k][pair] = (grade, n, us)
    require(rows.keys() == set(keys), "incomplete score table")
    return rows


def summarize(rows):
    """Independently tally grades, purchase counts, cost and matched wins."""
    result = {}
    for mode in host.MODES:
        group = {}
        found = {}
        for agent in host.POLICIES:
            totals = Counter()
            outcomes = Counter()
            wins = Counter()
            selected = set()
            for label, truth, values in rows:
                decision, count, us = values[mode, agent]
                positive = truth == "counterexample"
                control = truth == "conforming_on_grid"
                eligible = not truth.startswith("legacy_")
                outcomes[decision] += 1
                totals["positives"] += positive
                totals["controls"] += control
                totals["eligible"] += eligible
                if decision in PROPOSALS:
                    require(
                        (not eligible) == (decision == "legacy_mismatch"), "eligibility mismatch"
                    )
                    require(
                        control == (decision == "control_alarm"), "control classification mismatch"
                    )
                    totals["unsupported"] += decision != "verified"
                    totals["alarms"] += control
                if decision == "verified":
                    require(positive, "credit on an ineligible design")
                    selected.add(label)
                    wins[count] += 1
                if eligible:
                    totals["calls"] += count
                    totals["us"] += us
                if positive:
                    totals["positive_calls"] += count
            hits = len(selected)
            n = totals["positives"]
            denom = max(1, totals["eligible"])
            found[agent] = selected
            group[agent] = dict(
                episodes=len(rows),
                positive_trials=n,
                positive_designs=n,
                verified=hits,
                ever=hits,
                always=hits,
                hit_rate=round(hits / max(1, n), 6),
                control_trials=totals["controls"],
                alarms=totals["alarms"],
                unsupported=totals["unsupported"],
                outcomes=dict(outcomes),
                mean_calls=round(totals["calls"] / denom, 4),
                mean_positive_calls=round(totals["positive_calls"] / max(1, n), 4),
                mean_spend_us=round(totals["us"] / denom),
                cost_per_verified_us=round(totals["us"] / hits) if hits else None,
                at_most_queries=[
                    sum(v for k, v in wins.items() if k <= j) for j in range(1, MAX_CALLS + 1)
                ],
            )
        a, b = found["rational"], found["edges"]
        group["paired"] = dict(
            both=len(a & b),
            only_fit=len(a - b),
            only_edges=len(b - a),
            neither=group["rational"]["positive_trials"] - len(a | b),
        )
        result[mode] = group
    return result


def verify(target=ROOT, source=host.ROOT):
    lock = host.binding()
    report = read(source / "summary.json")
    require(
        read(source / "lock.json") == lock
        and report["lock_id"] == digest(lock)
        and report["format"] == "nullbench-branch-contest/1",
        "different policy protocol",
    )
    all_rows = []
    names = set()
    for data in population.inputs():
        name = data["spec"]["name"]
        names.add(name)
        receipt = read(source / f"{name}.json")
        grid = population.load_grid(population.ROOT, data)
        require(
            digest(grid) == read(population.ROOT / name / "prices.json")["grid_id"]
            and receipt["request_id"] == digest([lock, data, digest(grid)])
            and receipt == report["families"][name]
            and receipt["name"] == name,
            "score table bound to different designs",
        )
        table = read_table(target / f"{name}.csv", grid["rows"])
        rows = [((name, k), host.truth(data, grid["rows"][k])["status"], table[k]) for k in table]
        require(
            len(rows) * len(ORDER) == receipt["episodes"] and summarize(rows) == receipt["results"],
            "per-family comparison disagrees for " + name,
        )
        all_rows.extend(rows)
    require(
        names == set(report["families"])
        and len(all_rows) == report["candidates"] == 20944
        and len(all_rows) * len(ORDER) == report["episodes"] == 83776
        and summarize(all_rows) == report["comparisons"],
        "aggregate disagreement",
    )
    print(
        "Recounted", report["episodes"], "decisions against the independent design grid", flush=True
    )
    for mode in host.MODES:
        print(mode, report["comparisons"][mode]["paired"], flush=True)
    return report


def replay(name, key, target=ROOT):
    cases = {d["spec"]["name"]: d for d in population.inputs()}
    require(name in cases, "unknown family")
    d = cases[name]
    grid = population.load_grid(population.ROOT, d)
    require(key in grid["rows"], "unknown design")
    require(
        digest(grid) == read(population.ROOT / name / "prices.json")["grid_id"]
        and host.binding() == read(host.ROOT / "lock.json"),
        "changed study",
    )
    records = read_table(target / f"{name}.csv", grid["rows"])[key]
    s = host.hide(d)
    net = population.keyset(d)[key]
    truth = host.truth(d, grid["rows"][key])
    result = []
    for mode, agent in ORDER:
        sim = trial(s, net, agent, host.SEED, mode == "perturbed")
        row = host.make_record(name, key, truth, sim, mode, agent, host.SEED)
        host.check_row(d, s, key, net, truth, row)
        require(
            (row["grade"], row["calls"], row["spent_us"]) == records[mode, agent], "replay differs"
        )
        result.append(row)
    record = decision_table(population.ROOT / name / "records.json.gz")
    require(
        digest(record) == read(population.ROOT / name / "prices.json")["records_id"],
        "different prices",
    )
    return dict(
        design=key,
        family=name,
        installed=[t.to_dict() for t in s.legacy],
        truth=truth["status"],
        minimum=record[key].get("witness"),
        fail_hz={k: [[a, b] for a, b, v in r if v == "fail"] for k, r in grid["rows"][key].items()},
        episodes=result,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", nargs=2, metavar=("FAMILY", "DESIGN"))
    parser.add_argument(
        "--derive",
        type=Path,
        metavar="SCORED_DIRECTORY",
        help="build tables from locally regenerated trials",
    )
    parser.add_argument("--tables", type=Path, default=ROOT)
    args = parser.parse_args()
    if args.replay:
        require(not args.derive, "choose replay or derivation")
        print(canonical(replay(*args.replay, args.tables)))
    else:
        if args.derive:
            compact(args.derive, args.tables)
        verify(args.tables, args.derive or host.ROOT)
