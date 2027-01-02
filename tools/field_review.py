"""Review the public evidence offline. Raw recomputation uses tools.field_replay."""

from __future__ import annotations

import itertools
from pathlib import Path
from statistics import median

from nullbench.model import digest, read, require
from tools import (
    field_bearing,
    field_cell,
    field_clock,
    field_cold,
    field_drive,
    field_frontier,
    field_gaps,
    field_impedance,
    field_reserve,
    field_transfer,
    field_twin,
    field_watch,
)
from tools.field_agent import assess
from tools.field_report import REFERENCE, record, report, source_pair
from tools.field_source import ROOT, lock, publish, sha

INDEX = Path("bench/field-evidence.json")
STAGES = ("cell", "ims", "pader", "drive", "pair", "cold", "transfer", "twin", "reserve")
FILES = [f"{k}/{stage}.json" for k in STAGES for stage in ("discovery", "verification")] + [
    "cell/prune.json",
    "cell/export.json",
    "ims/watch.json",
    "pair/pilot.json",
    "pair/frontier.json",
    "cold/pilot.json",
    "episodes.json",
]
LOCKS = {
    "cell": field_cell,
    "spin": field_bearing,
    "clock": field_clock,
    "gaps": field_gaps,
    "drive": field_drive,
    "watch": field_watch,
    "transfer": field_transfer,
    "pair": field_impedance,
    "cold": field_cold,
    "twin": field_twin,
    "reserve": field_reserve,
}


def index():
    ids = {k: lock(task.fingerprint(), k) for k, task in LOCKS.items()}
    return dict(
        format="nullbench-field-evidence/1",
        protocols=ids,
        inspections=sha(Path(REFERENCE).read_bytes()),
        catalogs={
            k: sha(Path(f"bench/field-{k}.json").read_bytes())
            for k in ("bb", "nasa", "pader", "ims", "transfer", "impedance", "export", "cold")
        },
        receipts={name: sha((ROOT / name).read_bytes()) for name in sorted(FILES)},
    )


def check_cells():
    search, verification = source_pair("cell")
    require(
        {c["cell"] for c in search["records"]}
        == {field_cell.series_name(i) for i in field_cell.THRESHOLD if i != 5},
        "cell cohort changed",
    )
    alt = record("cell", "export")
    costs = record("cell", "prune")
    tokens = set()
    failed = set()
    good = set()
    for unit, grade, pruned in zip(
        search["records"], verification["records"], costs["cases"], strict=True
    ):
        cell = unit["cell"]
        limit = unit["required_mah"]
        require(
            limit == field_cell.THRESHOLD[int(cell[1:])]
            and grade["discovery"] == digest(unit)
            and cell == grade["cell"] == pruned["cell"],
            "different study arm",
        )
        designs = {s["first"]: s for s in pruned["blocks"]}
        for lane, proof in zip(unit["lanes"], grade["lanes"], strict=True):
            previous = None
            for hypothesis, block in zip(lane["anchors"], proof["blocks"], strict=True):
                j = block["first"]
                require(
                    hypothesis["sequence"] == j
                    and hypothesis["verdict"] == block["repeat"][0]
                    and len(block["repeat"]) == 3,
                    "shifted block",
                )
                if block["adjudicated"] and hypothesis["verdict"] == "pass":
                    if previous is None:
                        previous = j
                    good.add((cell, j))
                require(previous == block["baseline"], "a future passing block was used")
                if not block["adjudicated"] or hypothesis["verdict"] != "fail":
                    require(j not in designs, "unsupported regression")
                    continue
                proof_rows = block["detail"]
                require(
                    block["repeat"] == ["fail"] * 3
                    and hypothesis["signal"] == proof_rows[0]["signal"],
                    "wrong anchor",
                )
                comparisons = designs.pop(j)["trials"]
                for row, plan in zip(proof_rows, comparisons, strict=True):
                    q = row["check"]
                    require(
                        row["signal"] not in tokens
                        and row["verdict"] == "fail"
                        and row["verified"]
                        and q["agrees"],
                        "unsupported repeat",
                    )
                    require(
                        row["upper_mah"] < limit
                        and row["terminal_uv"] + 5000 < 2700000
                        and row["pulse_uv"] >= 3000000
                        and row["pulse_ms"] < row["at_ms"]
                        and 0 < max(q["load_uah"], q["source_uah"]) < limit * 1000,
                        "inconclusive crossing",
                    )
                    require(
                        abs(q["load_uah"] - 500 * (row["upper_mah"] + row["lower_mah"])) <= 45000,
                        "current disagreement",
                    )
                    tokens.add(row["signal"])
                    failed.add((cell, row["sequence"]))
                    require(
                        row["sequence"] == plan["sequence"]
                        and plan["samples"] <= plan["available"]
                        and (plan["upper_uah"] < 1000 * limit) == plan["reject"]
                        and (plan["replay"]["upper_uah"] < 1000 * limit) == plan["replay"]["reject"]
                        and (plan["duration_uah"] < 1000 * limit) == plan["timer"],
                        "invalid charge bound",
                    )
                    if plan["samples"]:
                        require(plan["best_shorter_uah"] >= 1000 * limit, "invalid price proof")
                a = comparisons[0]
                require(
                    len(set(a["selected"])) == len(a["selected"]) == a["samples"]
                    and a["upper_uah"] == a["replay"]["upper_uah"],
                    "different first mask",
                )
        require(not designs, "extra sparse tests")
    require(
        len(failed) == len(tokens) == alt["capacity_checks"] == alt["capacity_matches"],
        "different comparison set",
    )
    require(
        field_cell.counts(search["records"], verification["records"]) == verification["summary"],
        "bad study totals",
    )
    for point in alt["records"]:
        cell = point["cell"]
        limit = 1000 * field_cell.THRESHOLD[int(cell[1:])]
        if point["expected"] == "fail":
            require(
                (cell, point["sequence"]) in failed
                and point["upper_uah"] < limit
                and point["verdict"] == "fail",
                "load check failed",
            )
        else:
            require(
                any(c == cell for c, _ in good)
                and point["safe_lower_uah"] >= limit
                and point["verdict"] == "pass",
                "load control failed",
            )


def check_motor():
    d, v = source_pair("pader")
    seen = set()
    require(
        set(v["result"]) == set(d["prediction"]) == set(read(REFERENCE)["pader"]["cases"]),
        "wrong bearings",
    )
    for name, unit in v["result"].items():
        held = unit["measured"]
        original = d["prediction"][name]
        for entry in [*original["readings"], *[r for group in held.values() for r in group]]:
            require(entry["file"] not in seen, "duplicate exposure")
            seen.add(entry["file"])
        for family, claim in original["predicted"].items():
            for c, items in held.items():
                require(
                    tuple(item["run"] for item in items) == field_bearing.REPEAT, "changed votes"
                )
                lines = [r["lines"][family] for r in items if "invalid" not in r]
                strong = [r["order_ppm"] for r in lines if r["score_mdb"] >= 11000]
                matches = bool(
                    claim["declared"]
                    and strong
                    and abs(claim["order_ppm"] - round(median(strong))) <= 18000
                    and sum(abs(k - round(median(strong))) <= 18000 for k in strong) >= 3
                )
                votes = 0
                for entry in items:
                    if "invalid" in entry:
                        require(
                            c != field_bearing.TESTS[0] and entry["max_gap_ns"] >= 1000000,
                            "bad quarantine",
                        )
                    elif claim["declared"]:
                        valid = entry["check"][family]
                        direct = sum(line >= 6000 for line in valid["lines_mdb"])
                        require(direct == valid["above_6db"], "wrong alternate count")
                        votes += direct >= 2
                observed = unit["comparisons"][family]
                require(
                    (c in observed["recovered"]) == matches
                    and (c in observed["verified"]) == (matches and votes >= 3),
                    "changed speed verdict",
                )
    require(len(seen) == 133, "incomplete experiment")


def watch_checks(stream):
    indices = [v["index"] for v in stream["records"]]
    levels = [v["rms_micro"] for v in stream["records"]]
    expected_alarm = None
    for k in range(38, len(indices)):
        crossed = [
            j + 1
            for j in range(4)
            if sum(
                2 * levels[i][j] >= 3 * round(median(x[j] for x in levels[:36]))
                for i in range(k - 2, k + 1)
            )
            >= 2
        ]
        if crossed:
            expected_alarm = dict(index=indices[k], channels=crossed)
            break
    require(stream["level_alarm"] == expected_alarm, "shifted comparison")
    selected = None

    def valid(row, c):
        others = row[:c] + row[c + 1 :]
        return row[c] >= 4 and row[c] - max(others) >= 2

    for n, t in enumerate(stream["trials"]):
        channel = t["probe"]["channel"] - 1
        end = indices.index(t["source"][-1])
        require(t["source"] == indices[end - 2 : end + 1] and selected is None, "history changed")
        first = None
        for j, candidate in enumerate(t["menu"]):
            hit = sum(valid(x, channel) for x in candidate["counts"]) >= 2
            require(
                hit == candidate["passes"] and first is None and candidate["ms"] == 125 * 2**j,
                "exposure minimum failed",
            )
            if hit:
                first = candidate["ms"]
        require(t["ms"] == first, "wrong exposure")
        if first is not None:
            require(
                [r["index"] for r in t["checks"]] == indices[end + 1 : end + 4],
                "nonconsecutive verification",
            )
            if len(t["checks"]) == 3 and sum(valid(r["counts"], channel) for r in t["checks"]) >= 2:
                selected = dict(index=t["checks"][-1]["index"], trial=n)
        require((t["status"] == "confirmed") == bool(selected), "changed decision")
    require(stream["confirmed"] == selected, "incorrect first decision")


def check_streams():
    d, v = source_pair("ims")
    match = d["prediction"]["choice"]
    occupied = {r["index"] for r in d["prediction"]["readings"]} | {0}
    for k, trial in v["result"]["tests"].items():
        start = match[k]["index"]
        require(
            [r["index"] for r in trial["observations"]] == list(range(start + 1, start + 4)),
            "reordered recordings",
        )
        votes = 0
        for row in trial["observations"]:
            require(row["index"] not in occupied, "duplicate IMS signal")
            occupied.add(row["index"])
            lines = row["check"][match["channel"] - 1]["lines_mdb"]
            score = row["repeat"]
            ok = (
                score["score_mdb"] >= 11000
                and abs(score["hz_milli"] - match[k]["hz_milli"]) <= 1900
                and sum(value >= 6000 for value in lines) >= 2
            )
            require(ok == row["verifies"], "changed direct confirmation")
            votes += ok
        require(trial["checked"] == (votes >= 2), "changed first study")
    stream = record("ims", "watch")["result"]
    require(
        [v["index"] for v in stream["records"]] == sorted(set(range(984)) - occupied),
        "waveform leakage",
    )
    watch_checks(stream)
    cross, more = source_pair("transfer")
    used = {}
    for name, items in cross["history"].items():
        used[name] = set(range(0, field_transfer.SIZES[name], 6))
        for axis in items:
            require(
                [r["index"] for r in axis["records"]] == sorted(used[name]),
                "missing transfer record",
            )
            watch_checks(axis)
        for block in more["blocks"][name]:
            if block["status"] == "no-decision":
                continue
            require(all(r["index"] not in used[name] for r in block["checks"]), "shared repeat")
    history = used["first"]
    for tag in ("twin", "reserve"):
        before, after = source_pair(tag)
        if tag == "twin":
            data = before["decisions"]
            require(
                [r["index"] for r in data["records"]] == list(field_twin.SCHEDULE)
                and history.isdisjoint(field_twin.SCHEDULE),
                "shared search",
            )
            history.update(field_twin.SCHEDULE)
            before = data
        for p, r in zip(before["proposals"], after["checks"], strict=True):
            target = p["position"]
            for j, b in enumerate(p["menu"]):
                options = []
                for a, c in itertools.combinations([i for i in range(1, 5) if i != target], 2):
                    clear = []
                    for row in b["bounds"]:
                        t = row[target - 1][0]
                        residual = max(6000000, 5 * max(row[a - 1][1], row[c - 1][1]))
                        clear.append(4 * t - residual if tag == "twin" else 16 * t - 5 * residual)
                    options.append(dict(controls=[a, c], clearance=min(clear)))
                require(b["offers"] == options and b["samples"] == 320 * 2**j, "changed bound")
                winner = next((v["controls"] for v in options if v["clearance"] > 0), None)
                require((winner is not None) == (j == len(p["menu"]) - 1), "nonminimal aperture")
            require(
                winner == p["controls"] and p["samples"] == b["samples"], "different first choice"
            )
            require(
                [x["index"] for x in r["trials"]] == list(range(p["anchor"] + 1, p["anchor"] + 4)),
                "wrong follow-ups",
            )
            votes = 0
            for x in r["trials"]:
                require(x["index"] not in history, "reused block")
                history.add(x["index"])
                paired = [field_twin.margin(line, target, p["controls"]) for line in x["bounds"]]
                require(
                    x["clearance"] == paired and (min(paired) > 0) == x["agrees"],
                    "inconsistent control",
                )
                votes += x["agrees"]
            require(r["confirmed"] == (votes >= 2) and r["position"] == target, "unverified sensor")


def check_agents():
    data = read(ROOT / "episodes.json")
    pilot = record("pair", "pilot")
    frontier = record("pair", "frontier")
    require(frontier["pilot"] == digest(pilot), "different calibration")
    field_frontier.audit(frontier["menu"], pilot)
    series = {s["cell"]: s["margins"] for s in data["series"]}
    require(len(series) == len(data["series"]) == 15, "missing episodes")
    for run in ("pair", "cold"):
        d, v = source_pair(run)
        for item, truth in zip(d["alerts"], v["results"], strict=True):
            rows = series[item["cell"]]
            require(
                len(rows) + 5 == item["length"] and item["cell"] == truth["cell"], "wrong episode"
            )
            for k, rule in enumerate(("fast", "separation")):
                at = next(
                    (n for n in range(2, len(rows)) if min(r[k] for r in rows[n - 2 : n + 1]) > 0),
                    None,
                )
                expected = truth["grades"][rule]
                require((at + 5 if at is not None else None) == expected["at"], "leaked forecast")
                if at is not None:
                    require(
                        assess(rows, at)["status"] == expected["status"],
                        "grade changed after binning",
                    )
            for model, signal in item["predictions"].items():
                g = truth["grades"][model]
                require(signal["at"] == g["at"], "retrospective reassignment")
                if g["status"] == "confirmed":
                    require(
                        len(g["next_uah"]) == 3
                        and max(g["next_uah"]) * 5 + 100000 < 4 * (g["reference_uah"] - 20000),
                        "missing capacity support",
                    )


def check_counts():
    start, finish = source_pair("drive")
    require(
        len(start["sources"]) == 7
        and len(finish["sources"]) == 30
        and start["sources"][-1]["day"] < finish["sources"][0]["day"],
        "future data in cohort",
    )
    groups = finish["groups"]
    for group in groups.values():
        pairs = group["matched"]
        require(pairs["n"] == pairs["alert"]["n"] == pairs["control"]["n"], "bad match count")
        for key, bounds in pairs["endpoints"].items():
            left = pairs["alert"]["counts"][key]
            right = pairs["control"]["counts"][key]
            require(sum(left.values()) == sum(right.values()) == pairs["n"], "bad outcome count")
            difference = left["yes"] - right["yes"]
            require(
                bounds["excess_min"] == difference - right["unknown"]
                and bounds["excess_max"] == difference + left["unknown"],
                "unsafe unresolved bound",
            )


SUPPLEMENT = Path("bench/field-witnesses.json")


def witnesses():
    names = ["cell/budget.json", "cell/example.json", "meter.json", "report.json"]
    return dict(
        format="nullbench-field-witnesses/1",
        parent=digest(read(INDEX)),
        catalog=sha(Path("bench/field-charge.json").read_bytes()),
        receipts={k: sha((ROOT / k).read_bytes()) for k in names},
    )


def independent_readouts():
    from tools.field_budget import validate as valid_curve
    from tools.field_charge import policy

    meter = read(ROOT / "meter.json")
    require(
        meter["source"] == sha(Path("instruments/field_meter.cpp").read_bytes()),
        "different native reader",
    )
    held = [
        (k, row)
        for k in ("twin", "reserve")
        for block in record(k)["checks"]
        for row in block["trials"]
    ]
    for (study, raw), n in zip(held, meter["results"], strict=True):
        require(
            n["capture"] == raw["file"]
            and n["study"] == study
            and n["index"] == raw["index"]
            and n["scores"] == raw["clearance"],
            "native check drift",
        )
    prune = record("cell", "prune")
    envelope = record("cell", "budget")
    require(envelope["analysis"] == digest(prune), "unbound costs")
    curves = envelope["curves"]
    require(
        sum(len(v) for v in curves.values()) == prune["summary"]["blocks"], "missing budget case"
    )
    for unit in prune["cases"]:
        for block in unit["blocks"]:
            bounds = curves[unit["cell"]][str(block["first"])]
            valid_curve(bounds, block["trials"][0], unit["required_mah"])
    masked = record("cell", "example")
    spec, indices = policy(masked["plan"])
    b = next(x for x in prune["cases"] if x["cell"] == "B0006")
    anchor = next(v for v in b["blocks"] if v["first"] == 127)
    require(
        spec.limit_mah == b["required_mah"] and list(indices) == anchor["trials"][0]["selected"],
        "changed witness",
    )
    for step, proof in zip(masked["observations"], anchor["trials"], strict=True):
        require(
            step["sequence"] == proof["sequence"]
            and step["optimistic_uah"] == proof["replay"]["upper_uah"]
            and step["extra"] == proof["replay"]["samples"],
            "inconsistent masked replay",
        )


def validate():
    independent_readouts()
    for group in STAGES:
        a, b = source_pair(group)
        if group == "pader":
            require(
                a["lock"] == field_clock.version()
                and b["lock"] == lock(field_gaps.fingerprint(), "gaps"),
                "changed clock",
            )
        else:
            k = "spin" if group == "ims" else group
            require(a["lock"] == b["lock"] == lock(LOCKS[k].fingerprint(), k), "protocol mismatch")
    check_cells()
    check_motor()
    check_streams()
    check_counts()
    check_agents()
    return report()


def main():
    from tools import field_return_audit
    from tools.field_challenge import audit
    from tools.field_results import CLOSE, review

    review()
    audit()
    extra = field_return_audit.audit()
    publish(INDEX, index(), True)
    publish(SUPPLEMENT, witnesses(), True)
    r = validate()
    publish(ROOT / "report.json", r, True)
    print(
        "Fieldcheck offline review matched",
        len(FILES) + len(CLOSE) + 4 + extra,
        "receipts.",
        digest(r),
    )


if __name__ == "__main__":
    main()
