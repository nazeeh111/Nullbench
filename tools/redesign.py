"""Stress installed suites with previously excluded topological changes."""

from __future__ import annotations

import argparse
import math
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from pathlib import Path

from nullbench.design import synthesize
from nullbench.emulator import demonstration_profile
from nullbench.journal import initial
from nullbench.model import (
    Tone,
    decision,
    digest,
    load_case,
    read,
    require,
    spice,
    voltage,
)
from nullbench.plan import compile_plan
from nullbench.rp import validate
from nullbench.sandbox import trial
from nullbench.search import analyze, replay
from nullbench.storage import put_once
from tools.census import run_program
from tools.evaluate import configurations, score, summarize
from tools.freeze import verify
from tools.hunt import save_checked, simulated
from tools.hypotheses import propose
from tools.redesign_lock import ROOT, verify_study
from tools.spicecheck import parse_output


def paired(spec, data, points, raw):
    candidate = next(iter(data["builds"]))
    require(set(raw) == {candidate, "reference"}, "bad solver set")
    largest = 0
    for key, z in raw.items():
        net = data["reference"] if key == "reference" else data["builds"][key]
        require(z["deck"] == spice(net, points), "different replay circuit")
        vals = parse_output(z["output"])
        require(set(vals) == {t.hz for t in points}, "missing AC evidence")
        for t in points:
            h = t.hz
            y = vals[h]
            require(math.isfinite(y), "invalid measurement")
            expected = abs(voltage(net, h))
            largest = max(largest, abs(y - expected))
            b, u = spec.band(h), spec.recipe(t.recipe).guard
            a = decision(b, y, u)
            require(
                a == decision(b, expected, u) and (key != "reference" or a == "pass"),
                "different acceptance",
            )
    require(largest < 1e-7, "transfer changed")
    return dict(samples=2 * len({t.hz for t in points}), maximum_delta=largest)


def one(path, out, program, check, policies):
    base = synthesize(read(path))
    s, ref, previous = load_case(base)
    old = read(Path("results/suites") / path.name)
    prior = initial(base)
    require(replay(base, old, ref)["verdict"] == "pass", "installed control rejected")
    original = propose(s, ref, prior)
    hardened = propose(s, ref, old)
    n = original["counts"].get("qualifying", 0)
    m = hardened["counts"].get("qualifying", 0)
    require(m <= n, "installation increased admissible set")
    stats = dict(
        cohort="pilot" if s.name == "ridge" else "transfer",
        screened_original=n,
        screened_installed=m,
        screened_after=m,
        previous_builds=len(previous),
        preserved=len(old["added"]),
        confirmed=False,
        extra_us=0,
    )
    evidence = dict(
        prior_id=digest(old),
        parent_case=digest(base),
        original_menu=original,
        installed_menu=hardened,
    )
    search = hardened["proposal"]
    folder = out / s.name
    sessions = []
    if search:
        key = search["id"]
        net = [*ref, *search["parts"]]
        data = {**base, "builds": {key: net}}
        require(replay(data, old, net)["verdict"] == "pass", "new topology does not escape")
        current = [*s.legacy, *(Tone(**t) for t in old["added"])]
        anonymous = replace(s, name="blind", title="Transfer", legacy=tuple(current))
        report = analyze({**data, "spec": asdict(anonymous)})
        truth = report["builds"][key]
        require(
            truth["status"] == "counterexample" and len(report["suite"]["added"]) == 1,
            "no compiled finding",
        )
        extra = report["suite"]["added"][0]
        w = truth["witness"]
        require(extra == dict(hz=w["hz"], recipe=w["recipe"]), "wrong fixed setting")
        suite = {**old, "added": [*old["added"], extra]}
        plan = compile_plan(data, suite)
        validate(plan, demonstration_profile(plan), False)
        require(
            replay(data, suite, net)["verdict"] == "fail"
            and replay(data, suite, ref)["verdict"] == "pass",
            "no separating test",
        )
        readings = set(current + [Tone(**extra)])
        recipe = min(s.recipes, key=lambda r: (r.guard, r.name))
        readings.add(Tone(search["forecast_hz"], recipe.name))
        for policy, seed, noisy in policies:
            result = trial(anonymous, net, policy, seed, noisy)
            result.update(
                case=s.name,
                build=key,
                agent=policy,
                seed=seed,
                mode="perturbed" if noisy else "ideal",
                grade=score(result, truth),
                truth=truth["status"],
            )
            readings.update(Tone(**t) for t in result["path"])
            sessions.append(result)
        points = sorted(readings)
        location = folder / "ngspice.json"
        if location.exists():
            proof = read(location)
        else:
            require(program and not check, "solver evidence required")
            proof = simulated(data, points, program)
        stats["ngspice"] = paired(s, data, points, proof)
        save_checked(location, proof, check)
        for name, response in proof.items():
            f = folder / (name + ".cir")
            if not check:
                put_once(f, response["deck"].encode())
            require(f.read_text() == response["deck"], "different saved deck")
        evidence.update(
            added=extra,
            probe=w,
            ruled_out=truth["cheaper_excluded"],
            proof=truth["proof"],
            solver_id=digest(proof),
            campaigns=sessions,
            input_id=digest(data),
            plan_id=plan["id"],
            suite_id=digest(suite),
        )
        after = propose(s, ref, suite)
        evidence["extended_menu"] = after
        p = after["counts"].get("qualifying", 0)
        require(p < m, "selected design still qualifies")
        stats.update(
            screened_after=p,
            confirmed=True,
            extra_us=w["cost_us"],
            alternative=key,
            attachment=search["attachment"],
            hz=w["hz"],
            recipe=w["recipe"],
            gain=round(w["gain"], 9),
        )
        for f, payload in [
            ("case.json", data),
            ("suite.json", suite),
            ("accepted.plan.json", plan),
        ]:
            save_checked(folder / f, payload, check)
    else:
        suite = old
    original_report = read(Path("results/cases") / path.name)
    require(
        digest(base) == original_report["input_id"] and old == original_report["suite"],
        "wrong installation",
    )
    classifications = Counter()
    for key, net in previous.items():
        before = original_report["builds"][key]["after"]
        after = replay(base, suite, net)["verdict"]
        require(before != "fail" or after == "fail", "old failure lost")
        require(
            original_report["builds"][key]["status"] != "conforming_on_grid" or after == "pass",
            "control regression",
        )
        classifications[before + " to " + after] += 1
    stats["previous_outcomes"] = dict(classifications)
    save_checked(folder / "admission.json", evidence, check)
    return dict(**stats, record_id=digest(evidence)), sessions


def summarize_group(records, episodes):
    counts = Counter()
    for r in records:
        counts.update(r["previous_outcomes"])
    return dict(
        families=len(records),
        confirmed=sum(x["confirmed"] for x in records),
        screened_original=sum(x["screened_original"] for x in records),
        screened_installed=sum(x["screened_installed"] for x in records),
        screened_after=sum(x["screened_after"] for x in records),
        extra_us=sum(x["extra_us"] for x in records),
        preserved=sum(x["preserved"] for x in records),
        previous_outcomes=dict(counts),
        episodes=len(episodes),
        agents=summarize(episodes) if episodes else {},
    )


def run(out=ROOT, exe=None, check=False):
    identity = verify_study()
    policies = list(configurations(verify()))
    require(bool(exe) != check, "supply exactly one of --check or --ngspice")
    if check:
        program, engine = None, read(out / "engine.json")
    else:
        program, engine = run_program(exe)
    save_checked(out / "engine.json", engine, check)
    records = {}
    items = defaultdict(list)
    for path in sorted(Path("bench/specs").glob("*/*.json")):
        record, sessions = one(path, out, program, check, policies)
        records[path.stem] = record
        items[record["cohort"]] += sessions
        print(
            path.stem,
            record["screened_original"],
            record["screened_installed"],
            record["screened_after"],
            record.get("alternative"),
            record.get("hz"),
            flush=True,
        )
    cohorts = {
        k: summarize_group([v for v in records.values() if v["cohort"] == k], items[k])
        for k in ("pilot", "transfer")
    }
    result = dict(
        format="nullbench-topology-challenge/1",
        lock_id=digest(identity),
        engine=engine,
        records=records,
        **cohorts,
    )
    require(
        sum(x["families"] for x in cohorts.values()) == 11
        and sum(x["preserved"] for x in cohorts.values()) == 32
        and sum(sum(x["previous_outcomes"].values()) for x in cohorts.values()) == 807,
        "population changed",
    )
    save_checked(out / "summary.json", result, check)
    for k, x in cohorts.items():
        print(k, {p: q for p, q in x.items() if p != "agents"})
    return result


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--ngspice", type=Path)
    a.add_argument("--out", type=Path, default=ROOT)
    a.add_argument("--check", action="store_true")
    args = a.parse_args()
    run(args.out, args.ngspice, args.check)
