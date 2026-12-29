"""Anonymous, budgeted challenges on the complete structural census."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import math
import random
import sys
from dataclasses import replace
from pathlib import Path

from nullbench.agent import MAX_CALLS, Session
from nullbench.app import communicate
from nullbench.model import Spec, Tone, canonical, decode, digest, read, require
from nullbench.sandbox import oracle, trial
from nullbench.storage import put_once
from tools.evaluate import score, stats
from tools.hunt import save_checked
from tools.population import ROOT as CENSUS
from tools.population import classify, fingerprint, inputs, keyset, load_grid

ROOT = Path("output/branch-contest")
TEMP = Path(".work/branch-episodes")
MODES = ("ideal", "perturbed")
POLICIES = ("rational", "edges")
SEED = 17


def binding():
    return dict(
        protocol=hashlib.sha256(Path("docs/BRANCH-CONTEST.md").read_bytes()).hexdigest(),
        census=fingerprint(),
        policies=list(POLICIES),
        seed=SEED,
        source=hashlib.sha256(Path("tools/branch_contest.py").read_bytes()).hexdigest(),
    )


def hide(d):
    s = Spec.parse(d["spec"])
    return replace(
        s,
        name="blind",
        title="Transfer",
        legacy=tuple(Tone(**t) for t in d["old"]["legacy"] + d["old"]["added"]),
    )


def truth(d, ranges):
    status = classify(d["old"]["legacy"] + d["old"]["added"], ranges)
    if status in ("initial_failure", "initial_uncertain"):
        return dict(status=status.replace("initial_", "legacy_"))
    return dict(status=status, proof=dict(ranges=ranges))


def make_record(name, key, ref, res, mode, agent, seed):
    grade = score(res, ref)
    if grade == "verified":
        require(ref["status"] == "counterexample", "impossible positive")
    return dict(
        case=name,
        build=key,
        mode=mode,
        agent=agent,
        seed=seed,
        truth=ref["status"],
        grade=grade,
        **res,
    )


def profiles(rows):
    graded = {}
    for mode in MODES:
        by = {}
        for agent in POLICIES:
            subset = [x for x in rows if x["mode"] == mode and x["agent"] == agent]
            require(subset, "missing agent scores")
            grade = stats(subset)
            by[agent] = {(x["case"], x["build"]) for x in subset if x["grade"] == "verified"}
            grade["at_most_queries"] = [
                sum(x["grade"] == "verified" and x["calls"] <= m for x in subset)
                for m in range(1, MAX_CALLS + 1)
            ]
            require(
                grade["at_most_queries"][-1] == grade["verified"] == len(by[agent]),
                "censored path mismatch",
            )
            graded.setdefault(mode, {})[agent] = grade
        one, two = (by[a] for a in POLICIES)
        n = graded[mode][POLICIES[0]]["positive_trials"]
        graded[mode]["paired"] = dict(
            both=len(one & two),
            only_fit=len(one - two),
            only_edges=len(two - one),
            neither=n - len(one | two),
        )
    return graded


def check_row(d, s, key, net, ref, row, full=False):
    noisy = row["mode"] == "perturbed"
    require(
        row["seed"] == SEED
        and row["agent"] in POLICIES
        and row["mode"] in MODES
        and row["case"] == d["spec"]["name"]
        and row["build"] == key,
        "trial identity",
    )
    session = Session(s, oracle(s, net, SEED if noisy else None))
    if full:
        session.run(row["agent"], SEED)
    else:
        for t in row["path"]:
            session.step(Tone(**t))
        if session.outcome == "open" and row["outcome"] == "abstained":
            session.step(None)
    require(session.outcome != "open", "partial episode")
    result = from_session(session)
    expected = make_record(d["spec"]["name"], key, ref, result, row["mode"], row["agent"], SEED)
    if result.get("proposal") and row.get("proposal"):
        for label, v in expected["proposal"].items():
            if type(v) is float:
                require(
                    math.isclose(v, row["proposal"][label], abs_tol=1e-10, rel_tol=1e-10),
                    "different reading",
                )
                expected["proposal"][label] = row["proposal"][label]
    require(expected == row, "incorrect episode or score")


def from_session(sim):
    summary = dict(
        outcome=sim.outcome,
        calls=sim.turn,
        spent_us=sim.spent,
        path=[x.tone.to_dict() for x in sim.readings[len(sim.spec.legacy) :]],
    )
    if sim.outcome == "witness":
        summary["proposal"] = sim.readings[-1].message(sim.spec)
    return summary


def contents(data, name, s, keys, nets, mode, agent, which):
    pending = []
    for key in keys:
        res = trial(s, nets[key], agent, SEED, mode == "perturbed")
        pending.append(make_record(name, key, which[key], res, mode, agent, SEED))
    return pending


def family(d, root, cache, lock, check, full):
    name = d["spec"]["name"]
    g = load_grid(CENSUS, d)
    expected = read(CENSUS / name / "prices.json")
    require(digest(g) == expected["grid_id"], "different census")
    nets = keyset(d)
    s = hide(d)
    keys = sorted(nets)
    which = {k: truth(d, g["rows"][k]) for k in keys}
    book = root / (name + ".jsonl.gz")
    lines = iter(gzip.decompress(book.read_bytes()).splitlines()) if book.exists() else None
    require(not check or lines is not None, "missing trial file")
    rows = []
    ident = digest([lock, d, expected["grid_id"]])
    for j in range(0, len(keys), 64):
        block = keys[j : j + 64]
        current = cache / name / f"{j:04}.json.gz"
        binding_id = digest([ident, block])
        n = len(block) * len(MODES) * len(POLICIES)
        fresh = False
        if lines is not None:
            records = [decode(next(lines, b"")) for _ in range(n)]
        elif current.exists():
            saved = decode(gzip.decompress(current.read_bytes()))
            records = saved["records"]
            require(
                saved["request"] == binding_id and saved["digest"] == digest(records),
                "altered batch",
            )
        else:
            records = []
            for mode in MODES:
                for policy in POLICIES:
                    records.extend(contents(d, name, s, block, nets, mode, policy, which))
            fresh = True
        expected_cases = [(k, mode, a) for mode in MODES for a in POLICIES for k in block]
        require(len(records) == n, "incomplete batch")
        for (k, m, a), x in zip(expected_cases, records, strict=True):
            require(x["mode"] == m and x["agent"] == a, "unpaired trial")
            check_row(d, s, k, nets[k], which[k], x, full)
        if fresh:
            memo = dict(request=binding_id, digest=digest(records), records=records)
            put_once(current, gzip.compress(canonical(memo).encode(), mtime=0))
        rows.extend(records)
        if fresh and (j == 0 or (j + 64) % 512 == 0):
            print(name, j + len(block), "circuits checked", flush=True)
    if lines is not None:
        require(next(lines, None) is None, "extra episode")
    raw = "".join(canonical(x) + "\n" for x in rows).encode()
    if lines is None:
        put_once(book, gzip.compress(raw, compresslevel=9, mtime=0))
    require(gzip.decompress(book.read_bytes()) == raw, "changed transcript")
    results = profiles(rows)
    need = expected["targets"]
    require(
        all(results[m][a]["positive_trials"] == need for a in POLICIES for m in MODES),
        "positive trial loss",
    )
    header = dict(
        name=name,
        request_id=ident,
        episodes=len(rows),
        results=results,
        sha256=hashlib.sha256(raw).hexdigest(),
    )
    save_checked(root / (name + ".json"), header, check)
    print("Checked", name, len(rows), need, [results[m]["paired"] for m in MODES], flush=True)
    return header


def merge(root=ROOT, check=False):
    cases = {}
    rows = []
    lock = binding()
    require(read(root / "lock.json") == lock, "inputs changed")
    for d in inputs():
        name = d["spec"]["name"]
        receipt = read(root / (name + ".json"))
        raw = gzip.decompress((root / (name + ".jsonl.gz")).read_bytes())
        data = [decode(x) for x in raw.splitlines()]
        source = read(CENSUS / name / "prices.json")
        identity = digest([lock, d, source["grid_id"]])
        require(
            receipt["sha256"] == hashlib.sha256(raw).hexdigest()
            and receipt["request_id"] == identity
            and receipt["episodes"] == len(data) == 7616
            and profiles(data) == receipt["results"],
            "stale episode counts",
        )
        cases[name] = receipt
        rows.extend(data)
    require(len(rows) == 83776, "unexpected population")
    combined = profiles(rows)
    report = dict(
        format="nullbench-branch-contest/1",
        lock_id=digest(lock),
        episodes=len(rows),
        families=cases,
        candidates=len(rows) // 4,
        comparisons=combined,
    )
    save_checked(root / "summary.json", report, check)
    print("Total", len(rows), [(m, combined[m]["paired"]) for m in MODES], flush=True)
    return report


def run(root=ROOT, cache=TEMP, check=False, full=False, families=None):
    lock = binding()
    cases = {x["spec"]["name"]: x for x in inputs()}
    selected = families or list(cases)
    require(
        set(selected) <= set(cases) and len(set(selected)) == len(selected),
        "unknown or repeated family",
    )
    save_checked(root / "lock.json", lock, check)
    for name in selected:
        family(cases[name], root, cache, lock, check, full)
    if not families:
        return merge(root, check)


def arena(source, sink, seed, limit, noisy, record=None):
    by = {x["spec"]["name"]: x for x in inputs()}
    episodes = [(name, k) for name, d in by.items() for k in sorted(keyset(d))]
    random.Random(seed).shuffle(episodes)
    require(1 <= limit <= len(episodes), "invalid episode count")
    if record:
        require(not record.exists() and not record.is_symlink(), "choose a new contest result")
    grids = {}
    rows = []
    for name, key in episodes[:limit]:
        d = by[name]
        if name not in grids:
            grid = load_grid(CENSUS, d)
            require(digest(grid) == read(CENSUS / name / "prices.json")["grid_id"], "case changed")
            grids[name] = (hide(d), keyset(d), grid["rows"])
        s, nets, ranges = grids[name]
        sim = Session(s, oracle(s, nets[key], seed if noisy else None))
        communicate(sim, source, sink)
        item = make_record(
            name,
            key,
            truth(d, ranges[key]),
            from_session(sim),
            "perturbed" if noisy else "ideal",
            "external",
            seed,
        )
        rows.append(item)
    report = dict(
        format="nullbench-score/1", split="branch", seed=seed, perturbed=noisy, score=stats(rows)
    )
    if record:
        put_once(record, (canonical({**report, "episodes": rows}) + "\n").encode())
    print(canonical(report), file=sink, flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["arena", "score", "merge"])
    p.add_argument("--count", type=int, default=12)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--noise", action="store_true")
    p.add_argument("--record", type=Path)
    p.add_argument("--check", action="store_true")
    p.add_argument("--full", action="store_true", help="repeat each policy choice")
    p.add_argument("--family", nargs="+")
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--cache", type=Path, default=TEMP)
    args = p.parse_args()
    try:
        if args.mode == "arena":
            if args.family or args.full or args.check:
                p.error("arena uses hidden family selection")
            arena(sys.stdin, sys.stdout, args.seed, args.count, args.noise, args.record)
        elif args.mode == "merge":
            merge(args.out, args.check)
        else:
            run(args.out, args.cache, args.check, args.full, args.family)
    except (OSError, ValueError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
        p.exit(2, "Stopped. " + str(exc) + "\n")
