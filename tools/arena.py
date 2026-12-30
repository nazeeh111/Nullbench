"""Drive a hardware policy through a line protocol or score a saved action sequence.

The evaluator never launches entrant code. It sends only allowed observations
and receives one setting at a time. An adjudicator should run the entrant
separately without file, network or answer access.
"""

from __future__ import annotations

import argparse
import hashlib
import random
import sys
from copy import deepcopy
from pathlib import Path

from nullbench.agent import Reading, propose
from nullbench.model import (
    Spec,
    Tone,
    canonical,
    decision,
    decode,
    digest,
    read,
    require,
    voltage,
)
from nullbench.storage import put_once
from tools.driver_data import MEMBERS, Meter, directory, source
from tools.driver_policy import grade, screen
from tools.fixed_trace import plan, verify
from tools.inverse import frac
from tools.next_probe import context
from tools.next_probe import grade as transfer_grade
from tools.resonance import suggest
from tools.resonance_trial import cost, eligible, original_data
from tools.trace_audit import external
from tools.trace_cases import STUDY_SEED, issue, observe
from tools.trace_io import json_bytes, recommended
from tools.trace_trial import RADII, cases


class Transfer:
    cap = 4
    kind = "transfer"

    def __init__(self, parent, truth, radius, seed):
        self.parent = parent
        self.net = truth["net"]
        self.radius = radius
        self.seed = seed
        self.trace = issue(parent, self.net, radius, seed)
        self.s, _, _, rows, _ = context(self.trace)
        require(all(v[-1] == "pass" for v in rows), "blocked installed checks")
        self.positive = truth["kind"] != "reference"
        self.seen = set(self.s.legacy)
        self.identity = digest([parent, truth, radius, seed])

    def visible(self):
        return {"trace": deepcopy(self.trace)}

    def measure(self, action):
        require(
            type(action) is dict and set(action) == {"hz", "recipe"},
            "expect an integer hz and a recipe",
        )
        t = Tone(**action)
        charge = self.s.cost(t)
        require(t not in self.seen, "repeat purchase")
        row = observe(
            self.parent, self.net, t, min(self.radius, self.s.recipe(t.recipe).guard), self.seed
        )
        band = self.s.band(t.hz)
        allowance = self.s.recipe(t.recipe).guard
        result = transfer_grade(band, frac(row["real"]), frac(row["imag"]), frac(allowance))
        # A noisy rejection can clear the guard when the exact nominal
        # response is outside the mask by less than the full guard.
        # The first measured rejection ends the episode either way.
        if result == "fail":
            gain = abs(voltage(self.net, t.hz))
            measured = abs(complex(row["real"], row["imag"]))
            if decision(band, gain, allowance) != "fail":
                result = "unconfirmed"
                self.borderline = dict(
                    hz=t.hz,
                    recipe=t.recipe,
                    gain=gain,
                    observed=measured,
                    limit_low=band.minimum,
                    limit_high=band.maximum,
                    guard=allowance,
                    model_grade=decision(band, gain, allowance),
                )
        require(
            decision(
                self.s.band(t.hz),
                abs(voltage(self.parent["reference"], t.hz)),
                self.s.recipe(t.recipe).guard,
            )
            == "pass",
            "unsuitable control",
        )
        self.trace["readings"].append(row)
        self.seen.add(t)
        return charge, result

    def inspect(self, actions, caught, exe=None):
        result = dict(instrument="simulated AC", repeat=None)
        if hasattr(self, "borderline"):
            result["borderline"] = self.borderline
        if exe:
            result["external"] = external(
                exe,
                {"healthy": (self.parent["reference"], self.seen), "unit": (self.net, self.seen)},
            )
        return result


class Impedance:
    cap = 8
    kind = "impedance"

    def __init__(self, key, choice, rows, positive, member):
        self.old = choice["action"]["sites"]
        self.values = dict(zip(self.old, choice["old"], strict=True))
        self.scale = choice["action"]["scale"]
        self.rows = rows
        self.band, self.amp = key.rsplit("_", 1)
        self.positive = positive
        self.identity = digest([member, key, choice["old"]])
        self.meter = Meter(rows[self.band, self.amp, "seed0"])
        require(
            [self.meter.measure(h, True) for h in self.old] == choice["old"]
            and screen(choice["old"], self.scale) == "pass",
            "changed initial readings",
        )

    def visible(self):
        return dict(
            installed=list(self.old),
            scale_ohm=self.scale,
            rule="fail above 3.1 times scale, pass through 2.9 times scale, coherence at least 0.95",
            units=["Hz", "ohm real", "ohm imaginary", "coherence"],
            observations=[[k, *v] for k, v in self.values.items()],
        )

    def measure(self, action):
        require(
            type(action) is dict and set(action) == {"hz"} and type(action["hz"]) is int,
            "expect an integer hz",
        )
        h = action["hz"]
        require(self.old[0] < h < self.old[-1] and h not in self.values, "duplicate or out of band")
        value = self.meter.measure(h, True)
        self.values[h] = value
        return cost(h), grade(value, self.scale)

    def inspect(self, actions, caught, exe=None):
        require(exe is None, "no simulation for archived measurements")
        result = dict(instrument="archived voltage and current", repeat=None)
        if caught:
            hz = actions[-1]["hz"]
            repeat = {}
            for kind in ("seed1", "sweep"):
                row = self.rows.get((self.band, self.amp, kind))
                if row is None:
                    repeat[kind] = "absent"
                    continue
                meter = Meter(row)
                before = [meter.measure(h, True) for h in self.old]
                after = meter.measure(hz, True)
                repeat[kind] = (
                    grade(after, self.scale)
                    if screen(before, self.scale) == "pass"
                    else "original_blocked"
                )
            result["repeat"] = repeat
        return result


def policy(name):
    queue = []

    def choose(message):
        if message["task"] == "impedance":
            old = message["installed"]
            obs = {r[0]: r[1:] for r in message["observations"]}
            h = suggest(old, obs, message["scale_ohm"], name)
            return {"hz": h} if h else {"stop": True}
        data = message["trace"]
        if name == "inverse":
            if not queue:
                report = plan(data, limit=12, rounds=12)
                verify(data, report)
                queue.extend(recommended(report))
            return queue.pop(0).to_dict() if queue else {"stop": True}
        s = Spec.parse(data["spec"])
        rows = tuple(
            Reading(Tone(x["hz"], x["recipe"]), x["real"], x["imag"], s.recipe(x["recipe"]).guard)
            for x in data["readings"]
        )
        t = propose(s, rows, 3000000 - message["spent_us"], message["purchases"], name, 17)
        return t.to_dict() if t else {"stop": True}

    return choose


def request(stream, reply):
    def choose(message):
        print(canonical(message), file=reply, flush=True)
        raw = stream.readline(1025)
        require(
            raw and len(raw) <= 1024 and raw.endswith("\n"),
            "expected one action followed by newline",
        )
        action = decode(raw)
        require(isinstance(action, dict), "expected a single action object")
        return action

    return choose


def play(task, choose, exe=None):
    events = []
    spent = 0
    outcome = "exhausted"
    initial = digest(task.visible())
    for n in range(task.cap):
        state = dict(
            format="nullbench-purchase/1",
            task=task.kind,
            purchases=n,
            remaining=task.cap - n,
            spent_us=spent,
            **task.visible(),
        )
        state_id = digest(state)
        action = choose(state)
        require(type(action) is dict, "missing action")
        if set(action) == {"stop"} and action["stop"] is True:
            outcome = "abstained"
            events.append(dict(state=state_id, action=action, cost_us=0, verdict="stop"))
            break
        charge, result = task.measure(action)
        spent += charge
        events.append(dict(state=state_id, action=deepcopy(action), cost_us=charge, verdict=result))
        if result in ("fail", "unconfirmed"):
            outcome = "witness" if result == "fail" else "unconfirmed"
            break
    hit = outcome == "witness"
    require(task.positive or not hit, "disagreement with the full-grid control")
    details = task.inspect([e["action"] for e in events], hit, exe)
    return dict(
        id=task.identity,
        initial=initial,
        final=digest(task.visible()),
        events=events,
        outcome=outcome,
        positive=task.positive,
        purchases=sum(x["cost_us"] > 0 for x in events),
        spent_us=spent,
        **details,
    )


def replay(task, prior, exe=None):
    events = iter(prior["events"])

    def advance(state):
        row = next(events, None)
        require(row and digest(state) == row["state"], "missing event or altered observation")
        return row["action"]

    row = play(task, advance, exe)
    require(next(events, None) is None and digest(row) == digest(prior), "receipt or grade differs")
    return row


def suite(seed, precision, shuffle=127):
    pool = [(p, t) for p, t in cases(seed) if not t.get("unavailable")]
    random.Random(shuffle).shuffle(pool)
    for p, t in pool:
        yield Transfer(p, t, RADII[precision], seed)


def recordings(folder, shuffle=127):
    for name in list(MEMBERS)[1:]:
        choices, audit = original_data(name)
        archive = folder if folder.is_file() else folder / (name + ".asdf")
        raw = source(name, archive=archive)
        require(hashlib.sha256(raw).hexdigest() == choices["member"], "changed archive")
        rows = directory(raw)
        items = list(eligible(choices).items())
        random.Random(shuffle).shuffle(items)
        for key, choice in items:
            positive = bool(audit["records"][key]["observations"]["seed0"]["grid"].get("fail"))
            yield Impedance(key, choice, rows, positive, choices["member"])
        del raw, rows


def scores(records):
    hits = [r for r in records if r["outcome"] == "witness"]
    positives = sum(r["positive"] for r in records)
    return dict(
        trials=len(records),
        eligible_violations=positives,
        caught=len(hits),
        unconfirmed=sum(r["outcome"] == "unconfirmed" for r in records),
        alarms=sum(not r["positive"] for r in hits),
        both_repeats=sum(r["repeat"] == {"sweep": "fail", "seed1": "fail"} for r in hits),
        purchases=sum(r["purchases"] for r in records),
        cost_us=sum(r["spent_us"] for r in records),
        first=sum(r["purchases"] == 1 for r in hits),
    )


def batch(tasks, chooser, config, *, prior=None, exe=None, limit=None):
    results = []
    if prior is not None:
        require(prior["settings"] == config, "different evaluation settings")
        saved = iter(prior["records"])
    for task in tasks:
        if prior is None:
            row = play(task, chooser(), exe)
        else:
            expected = next(saved, None)
            require(expected is not None, "missing trial")
            row = replay(task, expected, exe)
        results.append(row)
        if limit is not None and len(results) >= limit:
            break
    require(results, "empty evaluation")
    report = dict(
        format="nullbench-arena/1", settings=config, records=results, score=scores(results)
    )
    if prior is not None:
        require(digest(report) == digest(prior), "result or total changed")
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--policy", choices=["stdio", "inverse", "rational", "edges", "adaptive", "gaps"]
    )
    p.add_argument("--seed", type=int, default=STUDY_SEED, help="select new circuit graphs")
    p.add_argument("--order", type=int, default=127, help="deterministic permutation")
    p.add_argument("--precision", choices=list(RADII), default="standard")
    p.add_argument(
        "--archive", type=Path, help="use the DTU archive or folder of named .asdf members"
    )
    p.add_argument("--ngspice", help="independent AC replay of every purchased setting")
    p.add_argument("--limit", type=int, help="run a prefix for development only")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--out", type=Path, help="write a new replayable receipt")
    g.add_argument(
        "--check", type=Path, help="replay actions in a receipt and verify costs and outcomes"
    )
    a = p.parse_args(argv)
    try:
        require(a.limit is None or 1 <= a.limit <= 36, "invalid development limit")
        require(not (a.ngspice and a.archive), "use ngspice only on simulated transfers")
        require(not (a.check and a.policy), "choose replay or a policy")
        if a.archive:
            require(
                a.seed == STUDY_SEED and a.precision == "standard",
                "circuit options do not apply to records",
            )
            require(
                a.policy in (None, "rational", "adaptive", "gaps", "stdio"),
                "use an impedance policy",
            )
            tasks = recordings(a.archive, a.order)
        else:
            require(
                a.policy in (None, "rational", "edges", "inverse", "stdio"), "use a transfer policy"
            )
            tasks = suite(a.seed, a.precision, a.order)
        config = dict(
            task="impedance" if a.archive else "transfer",
            order=a.order,
            limit=a.limit,
            seed=None if a.archive else a.seed,
            precision=None if a.archive else a.precision,
            external=bool(a.ngspice),
        )
        prior = read(a.check) if a.check else None

        def choose():
            if a.policy == "stdio":
                return request(sys.stdin, sys.stdout)
            return policy(a.policy or ("rational" if a.archive else "inverse"))

        result = batch(tasks, choose, config, prior=prior, exe=a.ngspice, limit=a.limit)
        if a.out:
            put_once(a.out, json_bytes(result))
            require(read(a.out) == result, "different receipt")
        print(canonical(dict(format="nullbench-arena-score/1", **result["score"])), flush=True)
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OSError,
        ImportError,
        ArithmeticError,
        RecursionError,
    ) as err:
        p.error(str(err))


if __name__ == "__main__":
    main()
