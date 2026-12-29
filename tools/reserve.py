"""Compare nominal and guaranteed instrument tests on all released designs."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from nullbench.design import synthesize
from nullbench.model import (
    Tone,
    decision,
    digest,
    load_case,
    read,
    require,
    voltage,
)
from nullbench.plan import compile_plan, verify_plan
from nullbench.reserve import reserve
from tools.audit import at, min_cost, price, sweep


def audit(binary, data, r):
    """Check a necessary discrete bound, plus independent analog spot checks."""
    s, ref, builds = load_case(data)
    names = sorted(r["builds"])
    mini = deepcopy({**data, "builds": {k: builds[k] for k in names}})
    for recipe in mini["spec"]["recipes"]:
        recipe["guard"] *= 2
    grids = sweep(binary, mini)
    counts = sum(
        hi - lo + 1 for table in grids.values() for groups in table.values() for lo, hi, _ in groups
    )
    require(counts == (len(names) + 1) * s.size, "incomplete star-mesh sweep")
    excluded = set()
    for item in r["refinements"]:
        key, t = item["build"], Tone(**item["tone"])
        f = float(Fraction(item["proof"]["frequency"]))
        acceptable = "pass" if key == "reference" else "fail"
        obs = decision(
            s.band(t.hz),
            abs(voltage(ref if key == "reference" else builds[key], f)),
            2 * s.recipe(t.recipe).guard,
        )
        require(
            abs(f - t.hz) <= 1 and obs != acceptable, "refinement is not independently supported"
        )
        excluded.add((key, t.hz, t.recipe))

    # The end of every feasible coverage interval is either at a run boundary
    # minus the source radius, or the command just before a rejected point.
    winners = {}
    masks = {}
    for recipe in s.recipes:
        k = recipe.name
        bounds = {b - 1 for table in grids.values() for _, b, _ in table[k]}
        bounds.update(h - 1 for _, h, rname in excluded if rname == k)
        for h in sorted(bounds):
            if not any(b.lo < h < b.hi for b in s.bands):
                continue

            def ok(net, expected):
                return (net, h, k) not in excluded and all(
                    at(grids[net], {"recipe": k, "hz": f}) == expected for f in (h - 1, h, h + 1)
                )

            if not ok("reference", "pass"):
                continue
            group = 0
            charge = price(data["spec"], h, k)
            for i, name in enumerate(names):
                if ok(name, "fail"):
                    key = (charge, -h, k)
                    winners[name] = min(key, winners.get(name, key))
                    group |= 1 << i
            if group:
                masks[group] = min(charge, masks.get(group, charge))
    eligible = sum(1 << i for i, n in enumerate(names) if n in winners)
    expected_cost = min_cost(eligible, masks)
    require(
        expected_cost
        == r["suite_us"]
        == sum(
            price(data["spec"], t["hz"], t["recipe"])
            for t in r["suite"]["added"][r.get("preserved", 0) :]
        ),
        "independent suite lower bound differs",
    )
    checks = 0
    verified = set()
    for name, build in r["builds"].items():
        require((name in winners) == ("witness" in build), "robust feasibility differs")
        if name not in winners:
            continue
        w = build["witness"]
        require(
            (w["cost_us"], -w["hz"], w["recipe"]) == winners[name], "cheaper robust probe exists"
        )
        pairs = [(name, "fail", t) for t in (w, *build["caught_by"])]
        pairs.extend(("reference", "pass", t) for t in (w, *build["caught_by"]))
        if build["status"] == "guaranteed":
            pairs.extend((k, "pass", t.to_dict()) for k in [name, "reference"] for t in s.legacy)
        for key, desired, t in pairs:
            h, kind = t["hz"], t["recipe"]
            row = (key, desired, h, kind)
            if row in verified:
                continue
            verified.add(row)
            net = ref if key == "reference" else builds[key]
            for n in range(-8, 9):
                g = abs(voltage(net, h + n / 8))
                status = decision(s.band(h), g, 2 * s.recipe(kind).guard)
                require(status == desired, "independent fractional-frequency check failed")
                checks += 1
    return dict(
        integer_settings=counts,
        window_checks=checks,
        minimum_us=expected_cost,
        eligible=len(winners),
    )


def counts(r):
    records = r["builds"]
    totals = Counter(dict(guaranteed=0, conditional=0, no_robust_setting=0))
    totals.update(v["status"] for v in records.values())
    totals.update(
        nominal=len(records),
        feasible=sum("witness" in v for v in records.values()),
        nominal_probe_survives=sum(v["nominal_witness_robust"] for v in records.values()),
        nominal_suite_catches=sum(v["nominal_suite_catches"] for v in records.values()),
        extra_us_individual=sum(
            v["witness"]["premium_us"] for v in records.values() if "witness" in v
        ),
        tests=len(r["suite"]["added"]) - r.get("preserved", 0),
        suite_us=r["suite_us"],
        refinements=len(r["refinements"]),
    )
    return dict(totals)


def studies(root, data, nominal):
    """Check that the stronger campaigns, input, prior suite and delivered plans agree."""
    name = data["spec"]["name"]
    studies = {}
    for kind in ("reserve", "extension"):
        path = Path(root) / kind
        info = read(path / "summary.json")
        require(
            info["protocol_sha256"]
            == hashlib.sha256(Path("docs/RESERVE.md").read_bytes()).hexdigest(),
            "study protocol changed",
        )
        case = read(path / "cases" / (name + ".json"))
        suite = read(path / "suites" / (name + ".json"))
        plan = read(path / "plans" / (name + ".plan.json"))
        verify_plan(plan)
        link = info["cases"][name]
        require(
            digest(case) == link["report_id"]
            and case["input_id"] == digest(data)
            and case["nominal_report"] == digest(nominal),
            "study report differs from its input",
        )
        require(
            case["suite"] == suite
            and digest(plan) == digest(compile_plan(data, suite))
            and plan["id"] == link["plan_id"],
            "reserve plan or suite changed",
        )
        require(
            all(link["metrics"][k] == v for k, v in counts(case).items()), "reserve counts changed"
        )
        studies[kind] = case
    extra = studies["extension"]
    require(
        extra["prior_id"] == digest(nominal["suite"])
        and extra["suite"]["added"][: extra["preserved"]] == nominal["suite"]["added"],
        "prior assertions changed",
    )
    require(
        set(studies["reserve"]["builds"]) == set(extra["already_covered"]) | set(extra["builds"]),
        "inconsistent study scope",
    )
    return studies


def generate(out, baseline=Path("results"), *, compare=False, extend=False):
    require(not out.is_symlink(), "invalid output directory")
    if not compare:
        out.mkdir(parents=True, exist_ok=True)

    def record(name, data):
        # Plans contain immutable tuples in memory. Compare the exact JSON
        # representation that readers consume. Resume never replaces a file.
        import json

        from nullbench.storage import put_once

        path = out / name
        require(not path.is_symlink() and not path.parent.is_symlink(), "unexpected link")
        if not compare and not path.exists():
            put_once(
                path, (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
            )
        require(digest(read(path)) == digest(data), f"reserve changed {name}")

    Path(".work").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as folder:
        binary = (Path(folder) / "sweep").resolve()
        subprocess.run(
            [
                "c++",
                "-std=c++17",
                "-O3",
                "-Wall",
                "-Wextra",
                "-Werror",
                "tools/sweep.cpp",
                "-o",
                binary,
            ],
            check=True,
        )
        family = {}
        total = Counter()
        independent = Counter()
        for path in sorted(Path("bench/specs").glob("*/*.json")):
            data = synthesize(read(path))
            nominal = read(baseline / "cases" / path.name)
            r = reserve(data, nominal, prior=nominal["suite"] if extend else None)
            plan = compile_plan(data, r["suite"])
            verify_plan(plan)
            summary = counts(r)
            if extend:
                summary.update(
                    already_covered=len(r["already_covered"]),
                    preserved=r["preserved"],
                    prior_control_at_risk=len(r["reference_prior_not_guaranteed"]),
                )
                require(
                    r["suite"]["added"][: r["preserved"]] == nominal["suite"]["added"]
                    and r["prior_id"] == digest(nominal["suite"]),
                    "older tests changed",
                )
            validation = audit(binary, data, r)
            total.update(summary)
            independent.update(validation)
            family[path.stem] = dict(
                metrics=summary, audit=validation, report_id=digest(r), plan_id=plan["id"]
            )
            record(Path("cases") / path.name, r)
            record(Path("plans") / (path.stem + ".plan.json"), plan)
            record(Path("suites") / path.name, r["suite"])
            print(path.stem, summary, flush=True)

    require(
        len(family) == 11 and total["nominal"] + total.get("already_covered", 0) == 355,
        "wrong study population",
    )
    report = dict(
        format="nullbench-extension-study/1" if extend else "nullbench-reserve-study/1",
        protocol_sha256=hashlib.sha256(Path("docs/RESERVE.md").read_bytes()).hexdigest(),
        cases=family,
        totals=dict(total),
        independent=dict(independent),
    )
    record("summary.json", report)
    print("Aggregate", report["totals"], report["independent"], flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--extend", action="store_true")
    p.add_argument("--check", action="store_true")
    options = p.parse_args()
    generate(
        options.out or Path("output/extension" if options.extend else "output/reserve"),
        compare=options.check,
        extend=options.extend,
    )
