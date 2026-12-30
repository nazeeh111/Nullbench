"""A replayable, measurement-only load challenge. One optional scout, one final test.

Wire format is a single JSON object per line. Only the evaluator receives the
paired netlists, random seed and family name. The stdio policy is a text
protocol, not an execution sandbox for untrusted programs.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from collections import Counter
from pathlib import Path

from nullbench.model import Tone, canonical, decode, digest, read, require
from nullbench.storage import put_once
from tools.load_cases import loaded, truth
from tools.load_plan import MILLION, ROLES, fields, integer, parse, plan, target, timing
from tools.load_scout import suggest
from tools.load_seek import seek
from tools.load_showcase import pretty
from tools.load_trial import TASKS, H, episode, parents
from tools.trace_audit import external


def builtin(message):
    case = parse(message["spec"], message["readings"])
    if message["extra"]:
        case = parse(
            {**message["spec"], "hz": [message["extra"]["hz"]]}, message["extra"]["readings"]
        )
    fixed = plan(case, frontiers=False, diagnostic_only=bool(message["extra"]))
    action = fixed["action"]
    if not action and not message["extra"] and fixed["status"] in ("unresolved", "no-separation"):
        proposal = seek(case, message["domain"])
        action = proposal["action"]
        if action is None:
            new = suggest(case, message["domain"])
            if new:
                return dict(probe=new["hz"])
    if not action:
        return {"stop": True}
    return {"test": {k: action[k] for k in ("hz", "ohm", "recipe")}}


def benchmark(seed, count=1):
    integer(seed, 0, 2**31 - 1)
    integer(count, 1, 64)
    g = random.Random(seed)
    for parent in parents(seed, count):
        order = list(TASKS)
        g.shuffle(order)
        for task in order:
            yield parent, task, episode(parent, seed, task)


def score(case, pair, choice, domain):
    fields(choice, "hz ohm recipe")
    h = integer(choice["hz"], domain["low_hz"], domain["high_hz"])
    s = case.spec
    r = integer(choice["ohm"], s["low_ohm"], s["high_ohm"])
    m = next((v for v in s["menu"] if v["ohm"] == r), None)
    recipe = next((v for v in s["recipes"] if v["id"] == choice["recipe"]), None)
    require(m and recipe, "unpriced setting")
    actual = truth(s, pair, h, r)
    if actual["control"] <= float(target(s, recipe, "control")):
        status = "control-margin"
    elif actual["dut"] >= float(target(s, recipe, "dut")):
        status = "miss"
    else:
        status = "paired-rejection"
    return dict(
        outcome=status,
        retention_ppm={k: round(v * MILLION) for k, v in actual.items()},
        cost_us=timing(s, h, recipe, m)["cost_us"],
    )


def play(task, choose, *, executable=None):
    parent, condition, (observe, domain, pair, _) = task
    case, raw = observe(H)
    eligible = condition != "drift" and all(v["decision"] == "pass" for v in case.legacy())
    initial = case.identity()
    event = []
    extra = None
    result = dict(cost_us=0, outcome="abstain" if eligible else "held")
    for turn in (0, 1):
        # Round-trip isolate all mutable objects. A policy cannot alter the
        # evaluator's contract or actions by mutating an earlier message.
        msg = dict(
            format="nullbench-load-request/1",
            spec=case.spec,
            readings=raw,
            domain=domain,
            extra=extra,
            remaining_probes=1 - turn,
        )
        reply = choose(decode(canonical(msg)))
        require(type(reply) is dict and len(reply) == 1, "one action required")
        action = decode(canonical(reply))
        event.append(dict(request=digest(msg), reply=action))
        if "stop" in action:
            require(action["stop"] is True, "invalid stop")
            break
        if "probe" in action:
            h = integer(action["probe"], domain["low_hz"], domain["high_hz"])
            require(turn == 0 and h not in H, "repeated probe or budget exhausted")
            new, csv_rows = observe([h])
            extra = dict(hz=h, readings=csv_rows)
            continue
        fields(action, "test")
        cmd = action["test"]
        result = score(case, pair, cmd, domain)
        if not eligible:
            result["outcome"] = "invalid-claim"
        if executable:
            h = cmd["hz"]
            verify = {}
            for k in ROLES:
                r = cmd["ohm"] * (1 + (1 if k == "dut" else -1) * case.spec["ppm"] / MILLION)
                for value in (None, r):
                    verify[k, value] = loaded(pair[k], value), [Tone(h, cmd["recipe"])]
            result["simulator"] = external(executable, verify)
        break
    return dict(
        case=initial,
        graph=parent[2],
        condition=condition,
        events=event,
        extra_phasors=8 if extra else 0,
        **result,
    )


def request(stream, reply):
    def action(msg):
        print(canonical(msg), file=reply, flush=True)
        text = stream.readline(1025)
        require(
            text.endswith("\n") and len(text) <= 1024,
            "expected one JSON line under 1025 characters",
        )
        return decode(text)

    return action


def run(seed, count, policy=builtin, *, prior=None, executable=None):
    if prior:
        require(
            prior["seed"] == seed
            and prior["graphs"] == count
            and len(prior["scores"]) == count * len(TASKS),
            "different episode set",
        )
    scores = []
    for i, task in enumerate(benchmark(seed, count)):
        decide = policy
        if prior is not None:
            events = iter(prior["scores"][i]["events"])

            def decide(msg):
                record = next(events, None)
                require(record and digest(msg) == record["request"], "different observations")
                return record["reply"]

        scores.append(play(task, decide, executable=executable))
    summary = dict(
        episodes=len(scores),
        outcomes=dict(Counter(s["outcome"] for s in scores)),
        extra_phasors=sum(s["extra_phasors"] for s in scores),
        paired_us=sum(s["cost_us"] for s in scores),
    )
    result = dict(
        format="nullbench-load-score/1", seed=seed, graphs=count, scores=scores, summary=summary
    )
    if prior is not None:
        require(digest(prior) == digest(result), "different replay")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", type=int, default=37067)
    p.add_argument("--graphs", type=int, default=1)
    p.add_argument("--out", type=Path)
    p.add_argument("--ngspice", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--stdio", action="store_true", help="one JSON object per line")
    g.add_argument("--check", type=Path)
    a = p.parse_args()
    try:
        prior = read(a.check) if a.check else None
        result = run(
            a.seed,
            a.graphs,
            request(sys.stdin, sys.stdout) if a.stdio else builtin,
            prior=prior,
            executable=a.ngspice,
        )
        if a.out:
            put_once(a.out, pretty(result))
        print(canonical(dict(format="nullbench-load-result/1", **result["summary"])), flush=True)
    except (ValueError, TypeError, KeyError, IndexError, OSError, csv.Error) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
