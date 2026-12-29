"""Generate deterministic proof bundles and matched black-box transcripts."""

from __future__ import annotations

import argparse
import csv
import gzip
import itertools
from collections import Counter, defaultdict
from pathlib import Path

from nullbench.agent import POLICIES
from nullbench.design import delta, synthesize
from nullbench.model import Tone, canonical, digest, load_case, read, require, save
from nullbench.sandbox import trial
from nullbench.search import analyze, runs
from tools.freeze import verify


def topology(net):
    # Canonicalize all permutations of internal nodes for these small graphs.
    nodes = sorted({p for _, a, b, _ in net for p in (a, b)} - {"0", "in", "out"})
    require(len(nodes) <= 7, "benchmark isomorphism check is limited to seven internal nodes")

    def signature(order):
        perm = {p: f"n{i}" for i, p in enumerate(order)}
        return sorted((n[0], *sorted([perm.get(a, a), perm.get(b, b)])) for n, a, b, _ in net)

    return digest(min(signature(p) for p in itertools.permutations(nodes)))


def score(record, truth):
    if record["outcome"] != "witness":
        return record["outcome"]
    t = Tone(record["proposal"]["tone"]["hz"], record["proposal"]["tone"]["recipe"])
    if "proof" not in truth:
        return "legacy_mismatch"
    if any(a <= t.hz <= b for a, b in runs(truth["proof"], t.recipe, "fail")):
        return "verified"
    return "control_alarm" if truth["status"] == "conforming_on_grid" else "not_robust"


def stats(rows):
    pos = [r for r in rows if r["truth"] == "counterexample"]
    wins = [r for r in pos if r["grade"] == "verified"]
    groups = defaultdict(list)
    for r in pos:
        groups[r["case"], r["build"]].append(r["grade"] == "verified")
    eligible = [r for r in rows if "legacy_" not in r["truth"]]
    controls = [r for r in rows if r["truth"] == "conforming_on_grid"]
    return dict(
        episodes=len(rows),
        positive_trials=len(pos),
        verified=len(wins),
        hit_rate=round(len(wins) / max(1, len(pos)), 6),
        positive_designs=len(groups),
        ever=sum(any(v) for v in groups.values()),
        always=sum(all(v) for v in groups.values()),
        control_trials=len(controls),
        alarms=sum(r["outcome"] == "witness" for r in controls),
        unsupported=sum(r["outcome"] == "witness" and r["grade"] != "verified" for r in rows),
        mean_calls=round(sum(r["calls"] for r in eligible) / max(1, len(eligible)), 4),
        mean_positive_calls=round(sum(r["calls"] for r in pos) / max(1, len(pos)), 4),
        mean_spend_us=round(sum(r["spent_us"] for r in eligible) / max(1, len(eligible))),
        cost_per_verified_us=round(sum(r["spent_us"] for r in eligible) / len(wins))
        if wins
        else None,
        outcomes=dict(Counter(r["grade"] for r in rows)),
    )


def summarize(rows):
    return {
        mode: {
            p: stats([r for r in rows if r["mode"] == mode and r["agent"] == p]) for p in POLICIES
        }
        for mode in ("ideal", "perturbed")
    }


def configurations(lock):
    for p in POLICIES:
        for seed in lock["random_baseline_seeds"] if p == "random" else [17]:
            yield p, seed, False
        for seed in lock["robustness_seeds"]:
            yield p, seed, True


def evaluate(out):
    lock = verify()
    out.mkdir(exist_ok=True, parents=True)
    seen = set()
    families = {}
    allrows = []
    summary = {"format": "nullbench-benchmark/1", "lock": digest(lock), "cases": families}
    overview = []
    for split in ("development", "heldout"):
        splitrows = []
        files = sorted(Path("bench/specs", split).glob("*.json"))
        require(len(files) == (4 if split == "development" else 7), "missing or additional family")
        for path in files:
            data = synthesize(read(path))
            s, ref, nets = load_case(data)
            topo = topology(ref)
            require(topo not in seen, "repeated topology")
            seen.add(topo)
            require(
                all(topology(net) == topo for net in nets.values()),
                "topology changed in a substitution",
            )
            report = analyze(data)
            save(out / "cases" / (s.name + ".json"), report)
            save(out / "suites" / (s.name + ".json"), report["suite"])
            rows = []
            counts = Counter()
            for name, item in sorted(report["builds"].items()):
                status = item["status"]
                counts[status] += 1
                w = item.get("witness", {})
                overview.append(
                    dict(
                        split=split,
                        case=s.name,
                        build=name,
                        truth=status,
                        legacy=";".join(q["verdict"] for q in item["legacy"]),
                        hz=w.get("hz", ""),
                        recipe=w.get("recipe", ""),
                        gain=w.get("gain", ""),
                        guard=w.get("guard", ""),
                        cost_us=w.get("cost_us", ""),
                        cheaper_excluded=item.get("cheaper_excluded", ""),
                        after=item["after"],
                        changes=canonical(delta(ref, nets[name])),
                    )
                )
                for p, seed, noisy in configurations(lock):
                    r = trial(s, nets[name], p, seed, noisy)
                    rows.append(
                        dict(
                            case=s.name,
                            build=name,
                            split=split,
                            truth=status,
                            mode="perturbed" if noisy else "ideal",
                            agent=p,
                            seed=seed,
                            grade=score(r, item),
                            **r,
                        )
                    )
            families[s.name] = {
                "split": split,
                "topology": topo,
                "title": s.title,
                "input_id": report["input_id"],
                "builds": len(nets),
                "counts": dict(counts),
                "tests": len(report["suite"]["added"]),
                "naive_us": report["selection"]["standalone_us"],
                "suite_us": report["selection"]["total_us"],
                "catalogue": s.size,
                "agents": summarize(rows),
            }
            splitrows.extend(rows)
            print(
                s.name,
                dict(counts),
                "tests",
                families[s.name]["tests"],
                "blind",
                families[s.name]["agents"]["ideal"]["rational"]["hit_rate"],
                flush=True,
            )
        summary[split] = summarize(splitrows)
        allrows.extend(splitrows)
    summary["totals"] = {
        "builds": len(overview),
        "episodes": len(allrows),
        "counts": dict(Counter(x["truth"] for x in overview)),
        "tests": sum(x["tests"] for x in families.values()),
        "suite_us": sum(x["suite_us"] for x in families.values()),
        "naive_us": sum(x["naive_us"] for x in families.values()),
    }
    save(out / "summary.json", summary)
    with (out / "designs.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(overview[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(overview)
    with gzip.GzipFile(filename=str(out / "episodes.jsonl.gz"), mode="wb", mtime=0) as f:
        for r in allrows:
            f.write((canonical(r) + "\n").encode())
    print(summary["totals"], flush=True)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("results"))
    evaluate(p.parse_args().out)
