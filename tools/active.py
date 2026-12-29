"""Blind transfer to active filters, fixed simulation regressions and public host.

Only analytic or archived responses are used. There is no instrument interface.
"""

from __future__ import annotations

import argparse
import cmath
import gzip
import hashlib
import math
import random
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from nullbench.agent import Reading, Session
from nullbench.app import communicate
from nullbench.forest import atlas
from nullbench.model import (
    Spec,
    Tone,
    canonical,
    decision,
    decode,
    digest,
    read,
    require,
)
from nullbench.search import cheaper_count, cover, points
from nullbench.storage import put_once
from tools.active_freeze import ROOT, locked
from tools.active_spice import CACHE, code, deck, job_id, values
from tools.evaluate import configurations, score, stats, summarize
from tools.freeze import verify as original_policy
from tools.opamps import cases, response, voltage


def grade(s, tests, lookup):
    entries = []
    for t in tests:
        value = abs(lookup(t.hz))
        label = decision(s.band(t.hz), value, s.recipe(t.recipe).guard)
        entries.append(dict(tone=t.to_dict(), gain=round(value, 11), verdict=label))
    outcomes = {r["verdict"] for r in entries}
    return dict(
        verdict="fail"
        if "fail" in outcomes
        else "uncertain"
        if "uncertain" in outcomes
        else "pass",
        readings=entries,
    )


def optimum(s, r, info):
    prices = []
    for kind, rows in info["ranges"].items():
        for a, b, state in rows:
            if state == "fail":
                prices.append((s.cost(Tone(b, kind)), a, b, kind))
    if not prices:
        return None
    price = min(prices)[0]
    options = []
    for cost, a, b, kind in prices:
        if cost != price:
            continue
        for h in range(b, a - 1, -1):
            if s.cost(Tone(h, kind)) != price:
                break
            gap = -s.band(h).margin(r.gain(h)) - s.recipe(kind).guard
            require(gap > 0, "nondecisive minimum")
            options.append((gap, h, kind))
    gap, h, kind = max(options)
    tone = Tone(h, kind)
    return dict(
        **s.describe(tone),
        excess=round(gap, 11),
        ties=len(options),
        cheaper_excluded=cheaper_count(s, tone),
    )


def analyze(case):
    s = Spec.parse(case["spec"])
    names = []
    records = {}
    models = {}
    for key, k in [("reference", case["reference"]), *case["builds"].items()]:
        r, proof = response(s.name, k)
        models[key] = r
        cert = atlas(s, r)
        del cert["forests"]
        old = grade(s, s.legacy, lambda h: voltage(r, h))
        labels = {v for rows in cert["ranges"].values() for _, _, v in rows}
        for x in old["readings"]:
            h = x["tone"]["hz"]
            require(
                any(
                    lo <= h <= hi and v == x["verdict"]
                    for lo, hi, v in cert["ranges"][x["tone"]["recipe"]]
                ),
                "wrong initial label",
            )
        if key == "reference":
            require(labels == {"pass"}, "reference blocked")
            control = dict(proof=cert, routh=proof, legacy=old)
            continue
        current = records[key] = dict(legacy=old, routh=proof)
        if old["verdict"] != "pass":
            current["status"] = "legacy_failure" if old["verdict"] == "fail" else "legacy_uncertain"
            current["initially_blocked_grid"] = cert
            continue
        names.append(key)
        current["proof"] = cert
        extra = optimum(s, r, cert)
        if extra:
            current.update(witness=extra, status="counterexample")
        else:
            current["status"] = "unresolved" if "uncertain" in labels else "conforming_on_grid"
    choices = points(s, [records[k]["proof"] for k in names], control["proof"])
    price, additional, states = cover(s, choices)
    # The published series never relies on the component which caused the miss.
    suite = dict(
        format="nullbench-active-suite/1",
        source="simulation",
        binding=digest([case["spec"], case["reference"]]),
        legacy=[t.to_dict() for t in s.legacy],
        added=[t.to_dict() for t in additional],
        extra_us=price,
    )
    for name, r in models.items():
        result = grade(s, [*s.legacy, *additional], r.gain)
        if name == "reference":
            require(result["verdict"] == "pass", "control regression")
            control["after"] = result["verdict"]
        else:
            rec = records[name]
            rec["after"] = result["verdict"]
            if rec["status"] == "counterexample":
                require(rec["after"] == "fail", "missed active regression")
    return dict(
        family=s.name,
        case_id=digest(case),
        suite=suite,
        reference=control,
        states=states,
        builds=records,
        counts=dict(Counter(x["status"] for x in records.values())),
    )


def receiver(s, r, serial, seed=None):
    def observe(t):
        z = voltage(r, t.hz)
        u = s.recipe(t.recipe).guard
        if seed is not None:
            rng = random.Random(int(digest([serial, seed, t.to_dict()])[:16], 16))
            z += cmath.rect(rng.uniform(0, 0.35 * u), rng.uniform(-math.pi, math.pi))
        return Reading(t, z.real, z.imag, u)

    return observe


@lru_cache(maxsize=300)
def fixed_model(name, x, y, ft):
    return response(name, dict(x=x, y=y, ft=ft))[0]


def play(s, key, k, item, policy, seed, noisy, interactive=None, actions=None):
    r = fixed_model(s.name, **k)
    blind = replace(s, name="anonymous", title="Transfer")
    observe = receiver(blind, r, digest([s.name, k]), seed if noisy else None)
    sim = Session(blind, observe)
    if interactive:
        communicate(sim, *interactive)
    elif actions is not None:
        for t in actions:
            sim.step(Tone(**t))
        if sim.outcome == "open":
            sim.step(None)
    else:
        sim.run(policy, seed)
    proposal = sim.readings[-1].message(blind) if sim.outcome == "witness" else {}
    path = sim.readings[len(s.legacy) :]
    record = dict(
        case=s.name,
        build=key,
        truth=item["status"],
        outcome=sim.outcome,
        calls=sim.turn,
        spent_us=sim.spent,
        proposal=proposal,
        path=[u.tone.to_dict() for u in path],
        agent=policy,
        seed=seed,
        mode="perturbed" if noisy else "ideal",
    )
    record["grade"] = score(record, item)
    return record


def write_record(path, obj, check):
    if not check:
        put_once(path, (canonical(obj) + "\n").encode())
    require(obj == read(path), "different " + str(path))


def run(root=ROOT, check=False, fresh=False):
    lock = locked()
    schedules = list(configurations(original_policy()))
    counters = Counter()
    families = {}
    all_trials = []
    for case in cases():
        s = Spec.parse(case["spec"])
        folder = root / s.name
        write_record(folder / "input.json", case, check)
        study = analyze(case)
        write_record(folder / "proof.json", study, check)
        write_record(folder / "suite.json", study["suite"], check)
        counters.update(study["counts"])
        episodes = folder / "episodes.jsonl.gz"
        lines = (
            [decode(line) for line in gzip.decompress(episodes.read_bytes()).splitlines()]
            if episodes.exists()
            else []
        )
        if check:
            require(lines, "missing trials")
        trials = []
        for key, k in sorted(case["builds"].items()):
            for policy, seed, noisy in schedules:
                previous = lines[len(trials)] if lines else None
                path = previous["path"] if previous and not fresh else None
                row = play(s, key, k, study["builds"][key], policy, seed, noisy, actions=path)
                if previous:
                    require(row == previous, "saved active episode differs")
                trials.append(row)
        if not lines:
            content = "".join(canonical(q) + "\n" for q in trials)
            put_once(episodes, gzip.compress(content.encode(), compresslevel=9, mtime=0))
            lines = [decode(row) for row in gzip.decompress(episodes.read_bytes()).splitlines()]
        require(trials == lines, "missing or extra active episodes")
        all_trials.extend(trials)
        families[s.name] = dict(
            counts=study["counts"],
            agents=summarize(trials),
            added=study["suite"]["added"],
            extra_us=study["suite"]["extra_us"],
            trials_id=digest(trials),
            proof_id=digest(study),
        )
        print(s.name, study["counts"], len(study["suite"]["added"]), flush=True)
    report = dict(
        format="nullbench-active-transfer/1",
        lock_id=digest(lock),
        source="simulation only",
        totals=dict(
            builds=sum(counters.values()),
            counts=dict(counters),
            episodes=len(all_trials),
            added=sum(len(x["added"]) for x in families.values()),
            extra_us=sum(x["extra_us"] for x in families.values()),
        ),
        comparison=summarize(all_trials),
        families=families,
    )
    require(
        report["totals"]["builds"] == 295 and len(all_trials) == 295 * len(schedules),
        "wrong active batch",
    )
    write_record(root / "summary.json", report, check)
    print(report["totals"], flush=True)
    for mode, p in report["comparison"].items():
        print(
            mode,
            {k: (x["verified"], x["positive_trials"], x["alarms"]) for k, x in p.items()},
            flush=True,
        )
    return report


def refit(root, cache, check=False):
    lock = locked()
    info = read((root if check else cache) / "manifest.json")
    require(info["lock_id"] == digest(lock), "grid lock changed")
    write_record(root / "manifest.json", info, check)
    all_rows = 0
    total = 0
    ids = set()
    for case in cases():
        s = Spec.parse(case["spec"])
        folder = root / s.name
        report = read(folder / "proof.json")
        suite = read(folder / "suite.json")
        require(
            suite == report["suite"] and report["case_id"] == digest(case), "wrong active suite"
        )
        tests = [*s.legacy, *(Tone(**t) for t in suite["added"])]
        paths = defaultdict(set)
        with gzip.open(folder / "episodes.jsonl.gz", "rt") as files:
            for line in files:
                row = decode(line)
                key = row["build"]
                paths[key].update(t["hz"] for t in row["path"])
        all_records = {}
        original = read(folder / "samples.json") if check else None
        for key, item in report["builds"].items():
            w = item.get("witness")
            if w:
                paths[key].add(w["hz"])
                paths["reference"].add(w["hz"])
        for key, k in [("reference", case["reference"]), *case["builds"].items()]:
            fp = folder / "decks" / (key + ".cir")
            text = deck(s, k)
            if not check:
                put_once(fp, text.encode())
            require(fp.read_bytes() == text.encode(), "deck differs")
            stem = code(s, key)
            ids.add(stem)
            logged = info["files"][stem]
            require(
                logged["request"] == job_id(s, k, info["engine"])
                and logged["worst_delta"] < 1e-6
                and logged["labels"] == s.size
                and logged["points"] * len(s.recipes) == s.size,
                "bad solver receipt",
            )
            need = paths[key] | {t.hz for t in tests}
            if check:
                v = {int(h): complex(*z) for h, z in original[key].items()}
            else:
                raw = gzip.decompress((cache / (stem + ".txt.gz")).read_bytes())
                require(hashlib.sha256(raw).hexdigest() == logged["raw_sha256"], "bad solver data")
                v = {h: z for h, z, b in values(raw, s) if h in need}
            require(set(v) == need, "incomplete retained readings")
            r, _ = response(s.name, k)
            for h, z in v.items():
                require(abs(voltage(r, h) - z) < 1e-6, "active phasor disagrees")
                for recipe in s.recipes:
                    require(
                        decision(s.band(h), abs(z), recipe.guard)
                        == decision(s.band(h), r.gain(h), recipe.guard),
                        "different label",
                    )
            if key == "reference":
                require(grade(s, tests, v.get)["verdict"] == "pass", "blocked control")
            else:
                item = report["builds"][key]
                require(grade(s, tests, v.get)["verdict"] == item["after"], "regression replay")
                if "witness" in item:
                    t = Tone(item["witness"]["hz"], item["witness"]["recipe"])
                    require(
                        grade(s, s.legacy, v.get)["verdict"] == "pass"
                        and grade(s, [t], v.get)["verdict"] == "fail",
                        "missing finding",
                    )
                    total += 1
            all_records[key] = {str(h): [z.real, z.imag] for h, z in v.items()}
            all_rows += len(v)
        write_record(folder / "samples.json", all_records, check)
    require(ids == set(info["files"]), "different population")
    x = read(root / "summary.json")
    require(total == x["totals"]["counts"]["counterexample"], "bad active census")
    audit = dict(
        format="nullbench-active-replay/1",
        summary_id=digest(x),
        manifest_id=digest(info),
        confirmed=total,
        retained=all_rows,
        **info["totals"],
    )
    write_record(root / "replay.json", audit, check)
    print(audit, flush=True)
    return audit


def inspect(root, name, key, original=False, grid=None):
    actual = {d["spec"]["name"]: d for d in cases()}
    require(name in actual, "unknown filter family")
    case = actual[name]
    s = Spec.parse(case["spec"])
    folder = root / s.name
    suite = read(folder / "suite.json")
    require(
        suite["binding"] == digest([case["spec"], case["reference"]])
        and suite["legacy"] == [t.to_dict() for t in s.legacy]
        and suite == read(folder / "proof.json")["suite"],
        "changed gate",
    )
    tests = list(s.legacy)
    if not original:
        tests.extend(Tone(**t) for t in suite["added"])
    if grid:
        require(key == "external", "external grid must have the external label")
        v = {h: z for h, z, _ in values(grid.read_bytes(), s)}
    else:
        require(key in {"reference", *case["builds"]}, "unknown circuit")
        if (folder / "samples.json").is_file():
            v = {int(h): complex(*z) for h, z in read(folder / "samples.json")[key].items()}
        else:
            # The source distribution omits the simulator's voltage tables.
            params = case["reference"] if key == "reference" else case["builds"][key]
            model = response(name, params)[0]
            result = grade(s, tests, lambda h: voltage(model, h))
            return {**result, "basis": "analytic small-signal simulation"}
    return grade(s, tests, v.get)


def contest(root, count, seed, noisy, source, sink):
    locked()
    population = []
    for case in cases():
        s = Spec.parse(case["spec"])
        report = read(root / s.name / "proof.json")
        require(report["case_id"] == digest(case), "wrong active case")
        for key, k in sorted(case["builds"].items()):
            population.append((s, key, k, report["builds"][key]))
    require(1 <= count <= len(population), "invalid trial count")
    rng = random.Random(seed)
    rng.shuffle(population)
    outcomes = [
        play(*params, "external", seed, noisy, interactive=(source, sink))
        for params in population[:count]
    ]
    result = dict(
        format="nullbench-score/1",
        split="active",
        seed=seed,
        perturbed=noisy,
        score=stats(outcomes),
    )
    print(canonical(result), file=sink, flush=True)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["evaluate", "verify", "pair", "check", "arena"])
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--family")
    p.add_argument("--build")
    p.add_argument("--original", action="store_true")
    p.add_argument("--grid", type=Path)
    p.add_argument(
        "--fresh", action="store_true", help="rerun every frozen policy decision during recheck"
    )
    p.add_argument("--noise", action="store_true")
    p.add_argument("--count", type=int, default=295)
    p.add_argument("--seed", type=int, default=17)
    a = p.parse_args()
    if a.command == "arena":
        contest(a.out, a.count, a.seed, a.noise, sys.stdin, sys.stdout)
    elif a.command == "check":
        result = inspect(a.out, a.family, a.build, a.original, a.grid)
        print(canonical(result))
        return {"pass": 0, "fail": 1, "uncertain": 3}[result["verdict"]]
    elif a.command == "pair":
        refit(a.out, a.cache)
    else:
        verify = a.command == "verify"
        run(a.out, verify, a.fresh)
        if verify:
            refit(a.out, a.cache, True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, IndexError, TypeError, ArithmeticError, OSError) as e:
        print(f"Invalid active study. {e}", file=sys.stderr)
        raise SystemExit(2)
