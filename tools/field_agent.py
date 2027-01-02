"""Stream ordinal impedance signals to a policy with a finite confirmation budget."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

from nullbench.model import canonical, decode, digest, read, require
from tools.field_pair import BASE, first_run, span
from tools.field_source import ROOT, publish

RULES = ("fast", "separation")
POLICIES = ("fast", "separation", "feedback")
BUDGET = 3
DEFAULT = 40829


def builtin(policy, msg):
    """Pure reference policy. Only the current message is visible."""
    if msg["stage"] == "choose":
        return {"rule": "separation" if policy == "separation" else "fast"}
    if msg["stage"] == "scan":
        return {"order": msg["positive_run"] >= 3}
    require(msg["stage"] == "follow", "bad phase")
    if policy != "feedback":
        return {"stop": True}
    # Reserve scarce assays when even the weakest of the three results
    # is still comfortably above the limit. Delay uses past feedback only.
    return {"skip": min(48, 4 * max(1, max(msg["bins"])))}


def check_action(request, action):
    require(type(action) is dict and len(action) == 1, "one JSON action required")
    if "stop" in action:
        require(action["stop"] is True, "invalid stop")
        return
    if request["stage"] == "choose":
        require(action.get("rule") in RULES, "choose a paired rule")
    elif request["stage"] == "scan":
        require(
            type(action.get("order")) is bool
            and (not action["order"] or request["positive_run"] >= 3),
            "unsupported verification",
        )
    else:
        require(
            request["stage"] == "follow"
            and type(action.get("skip")) is int
            and 0 <= action["skip"] <= 96,
            "invalid delay",
        )


def assess(rows, at):
    evidence = rows[at + 1 : at + 4]
    if len(evidence) != 3 or not all(r[3] for r in evidence):
        return dict(at=at + BASE, status="incomplete", bins=[])
    bins = [r[2] for r in evidence]
    return dict(at=at + BASE, status="confirmed" if max(bins) < 0 else "unconfirmed", bins=bins)


def play(case, prices, respond):
    """No length, series identity, cycle number or future sample enters the policy."""
    rows = case["margins"]
    actions = []

    def ask(**q):
        answer = respond(decode(canonical(q)))
        check_action(q, answer)
        actions.append(decode(canonical(answer)))
        return answer

    action = ask(stage="choose", exposure_us=prices, orders=BUDGET)
    rule = action.get("rule")
    tests = []
    scans = 0
    streak = 0
    i = 0
    if rule is not None:
        k = RULES.index(rule)
        while i < len(rows):
            value = rows[i][k]
            scans += 1
            streak = streak + 1 if value > 0 else 0
            remaining = BUDGET - len(tests)
            action = ask(
                stage="scan", visit=i + BASE, margin=value, positive_run=streak, orders=remaining
            )
            if action.get("stop"):
                break
            if not action["order"]:
                i += 1
                continue
            test = assess(rows, i)
            tests.append(test)
            if test["status"] != "unconfirmed" or len(tests) == BUDGET:
                break
            # These next three discharges are not disclosed before purchase.
            # Resume after the third. None of their impedances can be reused.
            action = ask(
                stage="follow", visit=i + BASE + 3, bins=test["bins"], orders=BUDGET - len(tests)
            )
            if action.get("stop"):
                break
            i += 4 + action["skip"]
            streak = 0
    onset = first_run([row[2] < 0 for row in rows])
    first_low = onset + BASE - 2 if onset is not None else None
    detected = bool(tests) and tests[-1]["status"] == "confirmed"
    if detected:
        status = "confirmed"
    elif first_low is not None:
        status = "miss"
    else:
        status = "quiet" if not tests else "unnecessary"
    cost = (scans + BASE) * Fraction(*prices[rule]) if rule else Fraction()
    return dict(
        cell=case["cell"],
        group=case["group"],
        rule=rule,
        scans=scans,
        tests=tests,
        outcome=status,
        first_low=first_low,
        delay=(tests[-1]["at"] + 3 - first_low if detected else None),
        exposure_us=span(cost),
        actions=actions,
    )


def summary(cases):
    totals = Counter()
    price = Fraction()
    for case in cases:
        totals[case["outcome"]] += 1
        totals["visits"] += case["scans"]
        totals["orders"] += len(case["tests"])
        for t in case["tests"]:
            if t["status"] != "confirmed":
                totals[t["status"]] += 1
        price += Fraction(*case["exposure_us"])
    return dict(totals=dict(totals), exposure_us=span(price))


def benchmark(dataset, models, seed, runner):
    require(type(seed) is int and 0 <= seed < 2**64, "invalid seed")
    require(dataset["rules"] == digest(models), "wrong rule menu")
    prices = {key: models[key]["per_scan_us"] for key in RULES}
    order = sorted(dataset["series"], key=lambda c: digest([seed, c["cell"]]))
    cases = [play(case, prices, runner) for case in order]
    return dict(
        format="nullbench-field-agent/1",
        seed=seed,
        episodes=digest(dataset),
        cases=cases,
        summary=summary(cases),
    )


def replay(dataset, models, record):
    pending = iter(action for case in record["cases"] for action in case["actions"])

    def answer(msg):
        action = next(pending, None)
        require(action is not None, "missing action")
        return action

    actual = benchmark(dataset, models, record["seed"], answer)
    require(digest(actual) == digest(record), "changed or excess action")
    return actual


def exchange(msg):
    print(canonical(msg), flush=True)
    raw = sys.stdin.buffer.readline(1025)
    require(len(raw) <= 1024 and raw.endswith(b"\n"), "invalid response")
    return decode(raw)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", type=int, default=DEFAULT)
    p.add_argument("--out", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--policy", choices=POLICIES)
    g.add_argument("--stdio", action="store_true")
    g.add_argument("--check", type=Path)
    a = p.parse_args()
    data = read(ROOT / "episodes.json")
    models = read(ROOT / "pair/pilot.json")["plans"]
    if a.check:
        require(not a.out, "check mode cannot write")
        result = replay(data, models, read(a.check))
    else:

        def reference(msg):
            return builtin(a.policy or "feedback", msg)

        result = benchmark(data, models, a.seed, exchange if a.stdio else reference)
        if a.out:
            publish(a.out, result)
    print(canonical(dict(stage="done", receipt=digest(result), **result["summary"])), flush=True)


if __name__ == "__main__":
    main()
