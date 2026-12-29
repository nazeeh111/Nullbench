"""Anonymous, budgeted JSON-lines judging service. This is a protocol, not a sandbox."""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

from nullbench.agent import Session
from nullbench.app import communicate
from nullbench.design import synthesize
from nullbench.model import canonical, digest, load_case, read, require
from nullbench.sandbox import oracle
from tools.evaluate import score, stats


def contest(split, seed, limit, noisy, source, sink, record=None):
    cases = {}
    episodes = []
    for path in sorted(Path("bench/specs", split).glob("*.json")):
        data = synthesize(read(path))
        spec, _, builds = load_case(data)
        report = read(Path("results/cases", path.name))
        require(digest(data) == report["input_id"], "grader inputs do not match")
        cases[spec.name] = spec, builds, report
        episodes.extend((spec.name, k) for k in sorted(builds))
    random.Random(seed).shuffle(episodes)
    require(1 <= limit <= len(episodes), "invalid episode count")
    results = []
    for name, k in episodes[:limit]:
        spec, builds, report = cases[name]
        sim = Session(spec, oracle(spec, builds[k], seed if noisy else None))
        communicate(sim, source, sink)
        truth = report["builds"][k]
        proposal = {}
        if sim.outcome == "witness":
            proposal = sim.readings[-1].message(spec)
        result = dict(
            case=name,
            build=k,
            truth=truth["status"],
            outcome=sim.outcome,
            calls=sim.turn,
            spent_us=sim.spent,
            proposal=proposal,
            path=[x.tone.to_dict() for x in sim.readings[len(spec.legacy) :]],
        )
        result["grade"] = score(result, truth)
        results.append(result)
    summary = {
        "format": "nullbench-score/1",
        "split": split,
        "seed": seed,
        "perturbed": noisy,
        "score": stats(results),
    }
    if record:
        with Path(record).open("x") as f:
            f.write(canonical({**summary, "episodes": results}) + "\n")
    print(canonical(summary), file=sink, flush=True)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--split", choices=["development", "heldout"], default="heldout")
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--count", type=int)
    p.add_argument("--noise", action="store_true")
    p.add_argument("--record")
    a = p.parse_args()
    try:
        contest(
            a.split,
            a.seed,
            a.count if a.count is not None else (616 if a.split == "heldout" else 191),
            a.noise,
            sys.stdin,
            sys.stdout,
            a.record,
        )
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"Episode rejected. {e}", file=sys.stderr)
        raise SystemExit(2)
