"""Reconcile Loadline decisions, study locks, calibration claims and acquisition records.

By default use only the checkout. The optional graph replay verifies every
bound and every positive decision against the circuit it did not see.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path

from nullbench.model import digest, read, require
from tools import (
    load_balance,
    load_bench,
    load_drift,
    load_figure,
    load_iq,
    load_rf,
    load_showcase,
    load_transfer,
    load_trial,
    load_trim,
)
from tools.load_plan import parse, validate_evidence
from tools.load_seek import seek
from tools.load_session import session

ROOT = Path("output/loadline")


def receiver():
    choice = read(load_iq.FORECAST)
    replay = read(load_iq.RECEIPT)
    trims = read(load_trim.RESULT)
    p = load_balance.plan()
    require(read(ROOT / "iq-suite.json") == p and not p["armed"], "receiver plan changed")
    require(
        replay["selection"] == digest(choice)
        and replay["protocol"] == trims["protocol"] == load_iq.lock(),
        "different frozen I/Q study",
    )
    h = choice["study"]["setting_mhz"]
    require(
        p["added_mhz"] == [h] and h == replay["study"]["setting_mhz"] == trims["setting_mhz"],
        "probe moved",
    )
    for record, label in [(choice, "reference"), (replay, "repeat")]:
        study = record["study"]
        require(
            study["grid_mhz"] == p["legacy_mhz"]
            and study["limit_ppm"] == p["max_image_ppm"]
            and study["radius_ppm"] == p["assumed_ratio_error_ppm"],
            "application differs",
        )
        for radius in load_iq.EVALUATE:
            cells = study["profiles"][str(radius)]
            require(set(cells) == set(load_iq.PAIRS), "missing transfer direction")
            for key, x in cells.items():
                require(
                    x["accepted"] == (max(x["end_upper_ppm"]) <= 10000)
                    and x["rules_out_static"] == (x["static_floor_ppm"] >= 10000)
                    and x["escape"]
                    == (x["accepted"] and x["rules_out_static"] and x["probe_lower_ppm"] > 10000),
                    "contradictory measurement grade",
                )
                if radius != load_iq.RADIUS:
                    continue
                material = trims["sources"][label][key]
                tab = material["schedule"]
                require(
                    not tab["armed"]
                    and x["escape"]
                    and tab["status"] == "covered"
                    and tab["worst_upper_ppm"] <= 10_000
                    and tab["radius_ppm"] == radius
                    and tab["minimum_bands"]["8"] == len(tab["bands"]),
                    "invalid measured-grid remedy",
                )
                cursor = load_iq.FIRST
                for e in tab["bands"]:
                    require(
                        cursor == e["first_mhz"]
                        and e["last_mhz"] + 1 - cursor == e["samples"] > 0
                        and all(type(t) is int and -512 <= t <= 511 for t in e["word"]),
                        "gap or invalid code",
                    )
                    cursor = e["last_mhz"] + 1
                require(cursor == load_iq.LAST + 1, "incomplete corrected band")
                if key != "input":
                    continue
                rows = material["upper_ppm"]
                require(
                    len(rows) == 601 and max(v[2] for v in rows) == tab["worst_upper_ppm"],
                    "trim curve changed",
                )
                for j, method in enumerate(("static", "repaired")):
                    counts = x[method]["counts"]
                    require(
                        sum(counts.values()) == 601
                        and counts["pass"] == sum(z[j] <= 10000 for z in rows)
                        and max(z[j] for z in rows) == x[method]["worst_upper_ppm"],
                        "curve and grades disagree",
                    )
                a, b, c = material["projections"]
                require(
                    c["lo"] - min(a["hi"], b["hi"]) == material["gap_ppm"] > 0,
                    "projection overlaps",
                )
    require(load_figure.OUTPUT.read_bytes() == load_figure.figure(), "receiver plot differs")
    return replay["study"]["profiles"]["2000"]["input"]


def graph_counts(data):
    require(
        data["protocol"] == load_trial.lock() and data["seed"] == load_trial.TEST,
        "different graph protocol",
    )
    graphs = data["graphs"]
    ids = {g["graph"] for g in graphs}
    require(
        len(graphs) == len(ids) == load_trial.COUNT and not ids.intersection(load_trial.earlier()),
        "duplicate or development graph",
    )
    for row in graphs:
        require(set(row["conditions"]) == set(load_trial.TASKS), "missing condition")
    for k in load_trial.TASKS:
        entries = [row["conditions"][k] for row in graphs]
        require(load_trial.tally(entries) == data["totals"][k], "different totals for " + k)
        for item in entries:
            action = item["action"]
            if action is not None:
                p = item["price"]
                require(
                    item["fixed"] == "ready"
                    and action["cost_us"] == p["ceiling_us"] >= p["floor_us"]
                    and action["cost_us"] >= item["oracle"]
                    and (not action["minimum_proved"] or p["floor_us"] == p["ceiling_us"]),
                    "wrong price",
                )
    return data["totals"]


def compare_graphs(actual, saved, variants):
    """Accept only an exact replay or the recorded, fully paired arithmetic variants.

    Changes to decisions, costs, selected frequencies, hidden graphs or a
    single unrecognized measurement/proof identity always fail.
    """
    desired = deepcopy(saved)
    result = deepcopy(actual)
    original = desired.pop("spice")
    if "spice" in result:
        new = result.pop("spice")
        require(
            all(new[k] == original[k] for k in ("points", "decks")) and new["worst_error"] < 1e-7,
            "simulator coverage changed",
        )
    corrections = 0
    require(digest(desired) == variants["base"], "unrecognized graph reference")
    for v in variants["alternates"]:
        row = result["graphs"][v["index"]]["conditions"][v["task"]]
        baseline = desired["graphs"][v["index"]]["conditions"][v["task"]]
        if (row["case"], row["proof"]) == (v["case"], v["proof"]):
            require(row["case"] != baseline["case"], "duplicate alternate")
            row["case"], row["proof"] = baseline["case"], baseline["proof"]
            corrections += 1
    require(
        digest(result) == digest(desired),
        "unknown graph, decision, acquisition or price discrepancy",
    )
    return corrections


def calibrations():
    data = read(load_rf.RECEIPT)
    require(data["protocol"] == load_rf.lock(), "different RF protocol")
    for k in ("plane1", "plane2"):
        r = data[k]
        require(
            sum(r["triples"].values()) == 401
            and sum(t["count"] for t in r["all_standards"]["groups20"]) == 401,
            "incomplete RF grid",
        )
        for totals in r["all_standards"]["levels"].values():
            require(sum(totals.values()) == 401, "missing calibration classifications")
    require(data["plane2"]["same_target"]["selected"]["count"] == 2005, "missing target")
    for k in ("injection_on_measurements", "injection_on_simulation"):
        for r in data[k].values():
            require(
                r["trials"] == r["identified"] + r["ambiguous"] + r["wrong"]
                and 0 <= r["largest_residual_correct"] <= r["trials"],
                "missing injection trial",
            )
    return data["injection_on_measurements"]["10000"]


def transfer():
    data = read(ROOT / "transfer.json")
    require(
        data["long"] == load_transfer.lock()
        and data["direct_checks"]
        and len(data["records"]) == 7,
        "missing long records",
    )
    for row in data["records"]:
        for p in row["policies"].values():
            seen = set(row["installed"])
            require(len(p["choices"]) == 9 and len(p["path"]) == 8, "incorrect transfer budget")
            for h, choices in zip([None, *p["path"]], p["choices"], strict=True):
                if h is not None:
                    require(h not in seen and min(seen) < h < max(seen), "invalid transfer point")
                    seen.add(h)
                if choices:
                    require(
                        choices[0] in seen
                        and set(choices[1]) <= seen
                        and 1 <= len(choices[1]) <= 2,
                        "unmeasured selection",
                    )
    require(
        data["totals"] == load_transfer.summarize(data["records"]), "different long record scores"
    )
    return data["totals"]["track"]


def demos():
    saved = read(ROOT / "rehearsal.json")
    for name in ("divider", "resonance", "double", "unstable"):
        s, raw, _, domain, supplement = load_showcase.example(name)
        case = parse(s, raw)
        run = session(case, domain, supplement)
        validate_evidence(case, run["report"])
        if name == "unstable":
            require(
                run["program"] is None and run["report"]["status"] == "fixture-hold",
                "drift admitted",
            )
            continue
        row = saved[name]
        require(
            run["program"] == row["program"] and not row["program"]["armed"], "different experiment"
        )
        load_bench.history(s, row["suite"])
        record = row["simulation"]
        added = row["suite"]["added"][0]
        require(
            record["promoted"] == digest(row["suite"])
            and added["runs"] == [g["run"] for g in record["grades"]]
            and added["program"] == run["program"]["id"]
            and added["test"] == load_bench.assertion(run["program"])
            and row["frames"] == sum(g["frames"] for g in [*record["grades"], row["repeat"]])
            and all(
                g["source"] == load_bench.SOURCE
                and not g["external_confirmation"]
                and g["status"] == "paired-rejection"
                for g in [*record["grades"], row["repeat"]]
            ),
            "wrong evidence tier",
        )
        if name == "resonance":
            r = saved["cover"]["certificate"]
            f = seek(case, domain)
            load_drift.check_receipt(r, s, domain, f)
            require(
                saved["cover"]["programs"] == load_drift.programs(case, domain, r)
                and saved["cover"]["independent_price"] == r["cost_us"],
                "different drift settings",
            )
    return saved["cover"]["independent_price"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    check = p.add_mutually_exclusive_group()
    check.add_argument("--graphs", action="store_true", help="regenerate all 256 episodes")
    check.add_argument("--compare", type=Path, help="verify an existing full graph replay")
    p.add_argument(
        "--ngspice", type=Path, help="also run the separate circuit simulator during --graphs"
    )
    p.add_argument("--frames", action="store_true", help="regenerate waveform rehearsals")
    args = p.parse_args()
    require(not args.ngspice or args.graphs, "--ngspice requires --graphs")
    primary = receiver()
    power = read(ROOT / "iq-power.json")
    require(
        power["protocol"] == load_iq.lock()
        and power["kind"] == "post-transfer"
        and not power["test"]["armed"]
        and power["test"]["mhz"] == [load_iq.FIRST, load_balance.PROBE],
        "different scalar receipt",
    )
    for name, source in power["sources"].items():
        pair = source["input"]["same_pair"]
        require(
            pair["sufficient_mhz"] == power["test"]["mhz"]
            and pair["minimum_scalar_readings"] == 4
            and pair["lower_image_ppm"] >= power["test"]["max_image_ppm"]
            and pair["largest_excluding_error_ppm"] >= pair["amplitude_error_ppm"],
            "invalid magnitude obstruction",
        )
        print("Scalar check", name, pair["lower_image_ppm"], "ppm unavoidable")
    print(
        "Independent receiver replay · new frequency lower bound", primary["probe_lower_ppm"], "ppm"
    )
    print("Injected errors", calibrations())
    print("Long recordings · repeat near-peak counts", transfer()["repeat"])
    print("Drift schedule in microseconds", demos())
    saved = read(ROOT / "graphs.json")
    counts = graph_counts(saved)
    for k in ("single", "twin", "coarse"):
        row = counts[k]
        print(k, row["between_recovered"], "of", row["between_tones"], "between-tone escapes found")
    if args.graphs or args.compare:
        values = (
            load_trial.trial(load_trial.TEST, load_trial.COUNT, args.ngspice)
            if args.graphs
            else read(args.compare)
        )
        graph_counts(values)
        n = compare_graphs(values, saved, read(ROOT / "numeric-variants.json"))
        print("All decisions agree · known numerical variants", n)
    if args.frames:
        load_showcase.reproduce()
    print("Loadline review passed")


if __name__ == "__main__":
    main()
