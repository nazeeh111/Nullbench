"""Recompute accessible cross-study summaries from the public, non-raw evidence."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from statistics import median

from nullbench.model import digest, read, require
from tools import field_agent, field_calendar, field_prune
from tools.field_bearing import TESTS
from tools.field_pair import GRID
from tools.field_source import ROOT, Archive
from tools.field_transfer import Additional

REFERENCE = "bench/field-inspections.json"


def record(group, name="verification"):
    return read(ROOT / group / (name + ".json"))


def source_pair(group):
    d = record(group, "discovery")
    v = record(group)
    require(v["discovery"] == digest(d), "unbound observations " + group)
    return d, v


def minutes(a, b):
    def parse(text):
        return datetime.strptime(text, "%Y.%m.%d.%H.%M.%S")

    seconds = int((parse(b) - parse(a)).total_seconds())
    return seconds // 60


def cells():
    d, v = source_pair("cell")
    small = record("cell", "prune")
    alt = record("cell", "export")
    require(small["evidence"] == alt["verification"] == digest(v), "unbound cell analyses")
    reports = []
    for start, item, prices in zip(d["records"], v["records"], small["cases"], strict=True):
        require(start["cell"] == item["cell"] == prices["cell"], "cell identity mismatch")
        blocks = []
        for lane in item["lanes"]:
            for b in lane["blocks"]:
                verdict = b["repeat"][0]
                blocks.append(
                    dict(
                        first=b["first"],
                        ambient_c=lane["ambient_c"],
                        nominal_a=lane["nominal_a"],
                        verdict=verdict,
                        verified=b["adjudicated"],
                        prior=b["baseline"],
                        stress=b["strong"],
                    )
                )
        blocks.sort(key=lambda b: b["first"])
        fails = [b for b in blocks if b["verified"] and b["verdict"] == "fail"]
        passes = [b for b in blocks if b["verified"] and b["verdict"] == "pass"]
        later = [(f, p) for f in fails for p in passes if p["first"] > f["first"]]

        def same(a, b):
            return (a["ambient_c"], a["nominal_a"]) == (b["ambient_c"], b["nominal_a"])

        transitions = [b for b in fails if b["prior"] is not None]
        reports.append(
            dict(
                cell=item["cell"],
                threshold_mah=start["required_mah"],
                blocks=len(blocks),
                alerts=sum(b["verdict"] == "fail" for b in blocks),
                confirmed=len(fails),
                passing=len(passes),
                first=fails[0]["first"] if fails else None,
                transition=transitions[0]["first"] if transitions else None,
                later_same=any(same(a, b) for a, b in later),
                later_different=any(not same(a, b) for a, b in later),
                stress_blocks=sum(b["stress"] for b in fails),
            )
        )
    return dict(
        totals=v["summary"]["totals"],
        reduced=field_prune.totals(small["cases"]),
        alternate=dict(
            rows=alt["capacity_checks"],
            matches=alt["capacity_matches"],
            outcomes=alt["recalculated"],
        ),
        cases=reports,
    )


def cell_lab():
    search, grade = source_pair("cell")
    extra = record("cell", "prune")
    result = []
    for initial, case, cost in zip(
        search["records"], grade["records"], extra["cases"], strict=True
    ):
        by_start = {v["first"]: v for v in cost["blocks"]}
        trials = []
        for lane in case["lanes"]:
            for b in lane["blocks"]:
                row = dict(
                    first=b["first"],
                    ambient=lane["ambient_c"],
                    load=lane["nominal_a"],
                    status=b["repeat"][0],
                    checked=b["adjudicated"],
                )
                if b["first"] in by_start:
                    row.update(baseline=b["baseline"], strong=b["strong"], readings=[])
                    for point, price in zip(
                        b["detail"], by_start[b["first"]]["trials"], strict=True
                    ):
                        row["readings"].append(
                            dict(
                                sequence=point["sequence"],
                                ms=point["at_ms"],
                                pulse=point["pulse_uv"],
                                terminal=point["terminal_uv"],
                                optimistic=point["upper_mah"],
                                archive=point["check"]["source_uah"],
                                load_uah=point["check"]["load_uah"],
                                planned=price["replay"],
                                available=price["available"],
                                shorter=price["best_shorter_uah"],
                                before=price["before_uah"],
                                minimum=price["samples"] if price["reject"] else None,
                            )
                        )
                    row["mask"] = by_start[b["first"]]["trials"][0]["selected"]
                trials.append(row)
        result.append(
            dict(
                unit=initial["cell"],
                threshold=initial["required_mah"],
                trials=sorted(trials, key=lambda r: r["first"]),
            )
        )
    return result


def surfaces():
    labels = read(REFERENCE)["pader"]["cases"]
    start, after = source_pair("pader")
    cases = []
    for unit, value in after["result"].items():
        proposed = start["prediction"][unit]["predicted"]
        verified = {
            c: sorted(k for k, r in value["comparisons"].items() if c in r["verified"])
            for c in TESTS
        }
        target = labels[unit]
        actual = set(target["defects"])
        got = set(verified[TESTS[0]])
        dropped = [
            dict(condition=c, run=sample["run"], max_gap_ns=sample["max_gap_ns"])
            for c, items in value["measured"].items()
            for sample in items
            if "invalid" in sample
        ]
        cases.append(
            dict(
                unit=unit,
                mode=target["mode"],
                expected=target["defects"],
                proposed=sorted(k for k, r in proposed.items() if r["declared"]),
                verified=verified,
                correct=sorted(got & actual),
                unsupported=sorted(got - actual),
                missed=sorted(actual - got),
                excluded=dropped,
            )
        )
    counts = {}
    for mode in ("healthy", "machined", "pitting"):
        group = [item for item in cases if item["mode"] == mode]
        counts[mode] = dict(
            units=len(group),
            expected=sum(len(x["expected"]) for x in group),
            correct=sum(len(x["correct"]) for x in group),
            matched_units=sum(bool(x["correct"]) for x in group),
            unsupported=sum(len(x["unsupported"]) for x in group),
            missed=sum(len(x["missed"]) for x in group),
        )
    return dict(primary=TESTS[0], counts=counts, cases=cases)


def trace_policy(history, names):
    first = history["confirmed"]
    proxy = history["level_alarm"]
    info = dict(
        waveforms=len(history["records"]),
        attempts=len(history["trials"]),
        comparison=proxy["index"] if proxy else None,
        confirmation=None,
    )
    if first:
        trial = history["trials"][first["trial"]]
        k = first["index"]
        info["confirmation"] = dict(
            index=k,
            stamp=names[k],
            frequency_millihz=trial["probe"]["hz_milli"],
            position=trial["probe"]["channel"],
            surface=trial["probe"]["family"],
            exposure_ms=trial["ms"],
            until_last_min=minutes(names[k], names[-1]),
            until_comparison_min=minutes(names[k], names[proxy["index"]]) if proxy else None,
        )
    return info


def machinery():
    report = read(REFERENCE)["ims"]["cases"]
    d, v = source_pair("ims")
    before = d["prediction"]["choice"]
    tests = v["result"]["tests"]
    names = sorted(Archive("ims").prefix)
    watch = record("ims", "watch")["result"]
    comparison = trace_policy(watch, names)
    identity = [before["channel"], before["family"]]
    check = all(t["checked"] for t in tests.values())
    retrospective = dict(
        position=identity[0],
        surface=identity[1],
        first=before["first"]["index"],
        frequency_millihz=before["first"]["hz_milli"],
        remaining_min=minutes(names[before["first"]["index"]], names[-1]),
        fresh=sum(len(t["observations"]) for t in tests.values()),
        replicated=sum(r["verifies"] for t in tests.values() for r in t["observations"]),
        documented=identity in report["second"]["defects"],
        repeated=check,
    )
    a = Additional()
    extra = []
    discovery, outcome = source_pair("transfer")
    for task, group in discovery["history"].items():
        limit = report[task]["files"]
        require(a.names[task][limit - 1] == report[task]["end"], "wrong report boundary")
        for j, (axis, block) in enumerate(zip(group, outcome["blocks"][task], strict=True), 1):
            facts = trace_policy(axis, a.names[task])
            finding = facts["confirmation"]
            covered = bool(finding and finding["index"] + 3 < limit)
            matches = bool(
                finding and [finding["position"], finding["surface"]] in report[task]["defects"]
            )
            extra.append(
                dict(
                    task=task,
                    axis=j,
                    documented_count=limit,
                    indexed_count=len(a.names[task]),
                    expected=report[task]["defects"],
                    inside=covered,
                    source_match=matches,
                    fresh=block.get("matches", False),
                    credit=covered and matches and block.get("matches", False),
                    **facts,
                )
            )
    exposures = []
    positions = {p for p, _ in report["first"]["defects"]}
    for part in ("twin", "reserve"):
        x, y = source_pair(part)
        planned = x["decisions"]["proposals"] if part == "twin" else x["proposals"]
        for design, proof in zip(planned, y["checks"], strict=True):
            p = design["position"]
            traces = proof["trials"]
            exposures.append(
                dict(
                    stage=part,
                    position=p,
                    controls=design["controls"],
                    at=design["anchor"],
                    samples=design["samples"],
                    documented=p in positions,
                    matches=sum(t["agrees"] for t in traces),
                    verified=proof["confirmed"],
                    attempted=[t["index"] for t in traces],
                    axes=[sum(t["clearance"][j] > 0 for t in traces) for j in (0, 1)],
                    windows=[
                        dict(samples=m["samples"], best=max(r["clearance"] for r in m["offers"]))
                        for m in design["menu"]
                    ],
                )
            )
    return dict(search=retrospective, watch=comparison, transfer=extra, locations=exposures)


def drive():
    d, v = source_pair("drive")
    group = v["groups"]["all"]
    paired = group["matched"]
    return dict(
        eligible=d["eligible"],
        alerts=d["alerts"],
        pairs=d["pairs"],
        new=d["new_since_first"],
        full=group["control"],
        alert=paired["alert"],
        control=paired["control"],
        differences={k: [z["excess_min"], z["excess_max"]] for k, z in paired["endpoints"].items()},
        days=len(v["sources"]),
        records=sum(q["rows"] for q in v["sources"]),
        flags=sum(q["flags"] for q in v["sources"]),
    )


def impedance():
    pilot = record("pair", "pilot")
    fit = record("cold", "pilot")
    rules = {}
    for k, model in {**pilot["plans"], "relative": fit["plan"]}.items():
        p = model["projection"]
        rules[k] = dict(
            high_millihz=GRID[p["high"]],
            low_millihz=GRID[p["low"]],
            axis=p["axis"],
            sign=p["sign"],
            exposure_us=model["per_scan_us"],
        )
    table = []
    totals = {}
    for study in ("pair", "cold"):
        _, v = source_pair(study)
        for row in v["results"]:
            groups = "CA" if study == "pair" else row["cell"].split("_")[0]
            table.append(dict(group=groups, cell=row["cell"], rules=row["grades"]))
        totals[study] = {
            k: dict(Counter(x["grades"][k]["status"] for x in v["results"]))
            for k in v["results"][0]["grades"]
        }
    return dict(
        candidates=pilot["projections"],
        feasible=pilot["feasible"],
        cheaper_pairs=pilot["cheaper_pairs"],
        full_us=pilot["full_us"],
        rules=rules,
        counts=totals,
        relative_training=dict(fit["ranking"]),
        cases=table,
    )


def games():
    data = read(ROOT / "episodes.json")
    models = record("pair", "pilot")["plans"]
    reports = {}
    for policy in field_agent.POLICIES:
        record_game = field_agent.benchmark(
            data, models, field_agent.DEFAULT, lambda msg: field_agent.builtin(policy, msg)
        )
        field_agent.replay(data, models, record_game)
        outcomes = [
            {k: v for k, v in row.items() if k not in ("actions", "exposure_us", "group")}
            for row in record_game["cases"]
        ]
        delays = [o["delay"] for o in outcomes if o["delay"] is not None]
        reports[policy] = dict(
            receipt=digest(record_game),
            cases=sorted(outcomes, key=lambda r: r["cell"]),
            summary=record_game["summary"],
            median_delay_twice=round(2 * median(delays)) if delays else None,
        )
    return reports


def report():
    analyses = games()
    return dict(
        format="nullbench-field-report/1",
        armed=False,
        acquisition="archives",
        inspections=digest(read(REFERENCE)),
        cells=cells(),
        surfaces=surfaces(),
        ims=machinery(),
        impedance=impedance(),
        drive=drive(),
        agent=analyses,
        calendar=field_calendar.reference(read(ROOT / "episodes.json"), analyses["feedback"]),
    )
