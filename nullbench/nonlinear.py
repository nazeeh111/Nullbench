"""Paired scope comparisons on a fixed, finite nonlinear transfer challenge."""

from __future__ import annotations

import math
from collections import Counter
from itertools import combinations, permutations, product

from .model import digest, require

BASE = "100Hz-1V"
ORDER = ("1kHz-1V", "1kHz-2V", "100Hz-2V")
CONDITIONS = (BASE, *ORDER)
FIXTURES = ("out", "in-T00-L10-D00", "in-T10-L10-D00")
VARIANTS = ("1f-1r", "2f-1r", "4f-1r")
LIMITS = {"level_db": 1, "level_guard_db": 0.1, "shape": 0.05, "shape_guard": 0.005}


def filename(fixture, preset, condition):
    require(
        fixture in FIXTURES
        and (preset == "real" or preset in VARIANTS)
        and condition in CONDITIONS,
        "unknown condition",
    )
    prefix = "real-diodes-" if preset == "real" else "synth-diodes-" + preset + "-"
    return prefix + fixture + "/" + condition + "/scope.csv"


def expected_names():
    return {
        filename(jig, setting, t)
        for jig in FIXTURES
        for setting in ("real", *VARIANTS)
        for t in CONDITIONS
    }


def examine(series):
    records = series["records"]
    require(
        series["format"] == "nullbench-scope-harmonics/1" and set(records) == expected_names(),
        "missing scope labels",
    )
    sources = {}
    for k, r in records.items():
        require(r["status"] in ("quarantine", "valid"), "bad scope grade")
        for field in ("sha256", "signal_id"):
            if field not in r:
                require(r["status"] == "quarantine", "incomplete signal provenance")
                continue
            sources.setdefault((field, r[field]), []).append(k)
        if r["status"] == "quarantine":
            require(r.get("reason") and "windows" not in r, "unexplained acquisition")
            continue
        expected = str(r["frequency_hz"]) + "Hz" if r["frequency_hz"] == 100 else "1kHz"
        require(
            r["frequency_hz"] in (100, 1000)
            and r["drive_vpk"] in (1, 2)
            and k.split("/")[1] == f"{expected}-{r['drive_vpk']}V",
            "wrong recorded stimulus",
        )
        require(
            r["sample_count"] == 32768
            and r["rate_hz"] >= 32 * r["frequency_hz"]
            and r["duration_ms"] * r["frequency_hz"] >= 10000
            and len(r["windows"]) == 2,
            "short capture",
        )
        for w in r["windows"]:
            require(set(w) == {"fit", "integral"}, "missing method")
            for v in w.values():
                require(
                    len(v) == 7
                    and all(type(x) in (float, int) and math.isfinite(x) and x >= 0 for x in v)
                    and v[0] > 0.005,
                    "invalid harmonic amplitudes",
                )
            a, b = w["fit"], w["integral"]
            require(
                abs(a[0] - b[0]) <= 0.02 * a[0]
                and all(abs(u / a[0] - v / b[0]) <= 0.01 for u, v in zip(a, b)),
                "harmonic estimates disagree",
            )
    collisions = sorted({tuple(sorted(group)) for group in sources.values() if len(group) > 1})
    require(series["collisions"] == list(map(list, collisions)), "duplicate table differs")
    require(
        all(records[k]["status"] == "quarantine" for group in collisions for k in group),
        "ambiguous records scored",
    )
    return records


def comparison(reference, candidate, *, control=False):
    """Compare both halves of both captures with two separate estimators."""
    if reference["status"] != "valid" or candidate["status"] != "valid":
        return {"decision": "unavailable", "level": "unavailable", "shape": "unavailable"}
    levels = []
    changes = []
    windows = [(0, 1)] if control else product((0, 1), repeat=2)
    for i, j in windows:
        for method in ("fit", "integral"):
            r = reference["windows"][i][method]
            c = candidate["windows"][j][method]
            levels.append(20 * math.log10(c[0] / r[0]))
            changes.append(
                math.sqrt(math.fsum((x / r[0] - y / c[0]) ** 2 for x, y in zip(r[1:], c[1:])))
            )

    def interval(values, guard, low, high):
        left, right = min(values) - guard, max(values) + guard
        return (
            "low"
            if right < low
            else "high"
            if left > high
            else "pass"
            if left >= low and right <= high
            else "uncertain"
        )

    level = interval(levels, LIMITS["level_guard_db"], -LIMITS["level_db"], LIMITS["level_db"])
    shape = interval(changes, LIMITS["shape_guard"], -math.inf, LIMITS["shape"])
    states = (level, shape)
    verdict = (
        "fail"
        if any(x in ("low", "high") for x in states)
        else "uncertain"
        if "uncertain" in states
        else "pass"
    )
    limits = lambda v: [round(min(v), 8), round(max(v), 8)]
    return dict(
        level=level,
        shape=shape,
        decision=verdict,
        level_range_db=limits(levels),
        shape_range=limits(changes),
    )


def tie(condition):
    h, v = condition.split("-")
    return (int(condition != BASE), 100 if h == "100Hz" else 10, int(v[0]), h)


def eligible_control(reference, candidate):
    result = comparison(reference, candidate)
    if comparison(reference, reference, control=True)["decision"] != "pass":
        return {
            **result,
            "decision": "unavailable",
            "level": "unavailable",
            "shape": "unavailable",
            "reason": "control",
        }
    return result


def evaluate_build(rows):
    # Only the fundamental at the original setting belongs to the old screen.
    old = rows[BASE]["level"]
    outcomes = [r["decision"] for r in rows.values()]
    failing = [k for k, r in rows.items() if r["decision"] == "fail"]
    if old != "pass":
        label = "incomplete" if old == "unavailable" else "legacy_blocked"
    elif failing:
        label = "application_miss"
    elif "unavailable" in outcomes:
        label = "incomplete"
    elif "uncertain" in outcomes:
        label = "unresolved"
    else:
        label = "pass_at_samples"
    best = min(failing, key=tie) if label == "application_miss" else None
    return dict(
        legacy=old,
        status=label,
        witness=best,
        extra_acquisitions=None if not best else int(best != BASE),
        unavailable=sum(v == "unavailable" for v in outcomes),
        conditions=rows,
    )


def penalties(group, order):
    counts = [0] * 4
    paths = {}
    spent = 0
    for k, r in group.items():
        if r["legacy"] != "pass":
            continue
        path = []
        found = None
        cost = 0
        for t in (BASE, *order):
            m = r["conditions"][t]["decision"]
            if m == "unavailable":
                continue
            cost += t != BASE
            path.append(t)
            if m == "fail":
                found = t
                for i in range(cost, 4):
                    counts[i] += 1
                break
        spent += cost
        paths[k] = dict(path=path, witness=found, spent=cost)
    return dict(order=list(order), hits_at_budget=counts, spent=spent, paths=paths)


def optimize(group):
    targets = {k for k, r in group.items() if r["status"] == "application_miss"}

    def catches(inputs):
        return {
            n
            for n in targets
            if any(group[n]["conditions"][k]["decision"] == "fail" for k in inputs)
        }

    # BASE waveform already exists. Regrading its shape is free of acquisitions.
    for n in range(4):
        options = [
            (BASE, *combo) for combo in combinations(ORDER, n) if catches((BASE, *combo)) == targets
        ]
        if options:
            choices = min(options, key=lambda menu: tuple(sorted(map(tie, menu))))
            outcomes = {}
            for k, record in group.items():
                tests = [record["conditions"][h]["decision"] for h in choices]
                outcomes[k] = (
                    "fail"
                    if "fail" in tests
                    else "incomplete"
                    if "unavailable" in tests
                    else "uncertain"
                    if "uncertain" in tests
                    else "pass"
                )
            return dict(settings=list(choices), paid=n, targets=sorted(targets), outcomes=outcomes)
    raise ValueError("infeasible scope regression")


def replay(series):
    records = examine(series)
    cases = {}
    suites = {}
    controls = {}
    for fixture in FIXTURES:
        group = {}
        controls[fixture] = {}
        for preset in VARIANTS:
            pairs = {}
            for t in CONDITIONS:
                ref = records[filename(fixture, "real", t)]
                cand = records[filename(fixture, preset, t)]
                controls[fixture][t] = comparison(ref, ref, control=True)
                pairs[t] = eligible_control(ref, cand)
            r = evaluate_build(pairs)
            group[preset] = r
            cases[fixture + "/" + preset] = r
        suites[fixture] = optimize(group)
        suite = suites[fixture]
        require(
            all(suite["outcomes"][k] == "fail" for k in suite["targets"]),
            "regression omitted a miss",
        )
        if suite["targets"]:
            require(
                all(controls[fixture][t]["decision"] == "pass" for t in suite["settings"]),
                "control fails a selected comparison",
            )
    paths = penalties(cases, ORDER)
    permutations_summary = [
        {k: v for k, v in penalties(cases, p).items() if k != "paths"} for p in permutations(ORDER)
    ]
    counts = Counter(r["status"] for r in cases.values())
    require(paths["hits_at_budget"][-1] == counts["application_miss"], "missed a paid screen")
    return dict(
        format="nullbench-diode-study/1",
        source=digest(series),
        cases=cases,
        suites=suites,
        controls=controls,
        policy=paths,
        all_orders=permutations_summary,
        limits=LIMITS,
        regular_pair=dict(Counter(r["status"] for n, r in cases.items() if n.endswith("1f-1r"))),
        altered_pairs=dict(
            Counter(r["status"] for n, r in cases.items() if not n.endswith("1f-1r"))
        ),
        total=dict(counts),
        acquisitions=dict(Counter(r["status"] for r in records.values())),
        independence="one cited hardware study, separate conditions, no field promotion",
    )
