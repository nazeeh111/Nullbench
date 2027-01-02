"""Choose only two added settings on independently measured converter sweeps.

The policy is shown the first ordered sweep. After its answer is fixed,
the grader opens a different sweep and evaluates all four possible losses.
"""

from __future__ import annotations

import argparse
import itertools
import sys
from collections import Counter
from pathlib import Path

from nullbench.model import canonical, decode, digest, read, require
from tools import field_adc as adc
from tools.field_linear import Point, contradiction, propose
from tools.field_link import identity, sweep
from tools.field_monitor import read_file
from tools.field_source import ROOT, publish, sha

FORMAT = "nullbench-field-challenge/1"


def question(board, points):
    require(len(points) >= 4, "insufficient sweep")
    return dict(
        format=FORMAT,
        stage="choose",
        original=[0, len(points) - 1],
        quantity="command" if board == "loop" else "mV",
        input_unit="ADC count",
        scale=1000,
        model=adc.MODEL[board].copy(),
        matching_radius=0 if board == "loop" else 150000,
        points=[[p.x, p.y] for p in points],
        allowed_additions=2,
        losses=1,
    )


def choose(q, policy):
    points = [Point(k, *v) for k, v in enumerate(q["points"])]
    if policy == "spacing":
        a, b = q["original"]
        return dict(add=[round(b / 3), round(2 * b / 3)])
    if policy == "largest":
        a, b = points[0], points[-1]

        def gap(v):
            return abs((v.x - a.x) * (b.y - a.y) - (b.x - a.x) * (v.y - a.y))

        selected = sorted(points[1:-1], key=lambda v: -gap(v))[:2]
        return dict(add=sorted(v.index for v in selected))
    require(policy == "maximin", "unknown policy")
    if points[-1].x - points[0].x <= 2 * q["model"]["u"]:
        return dict(stop=True)
    group, witness = propose(points, **q["model"])
    if score(group, q["model"])["status"] != "decisive":
        return dict(stop=True)
    return dict(add=witness["selection"][1:3])


def check(q, reply):
    if type(reply) is dict and set(reply) == {"stop"} and reply["stop"] is True:
        return None
    require(
        type(reply) is dict and set(reply) == {"add"} and type(reply["add"]) is list,
        "choose exactly two indices",
    )
    values = reply["add"]
    require(
        len(values) == 2
        and all(type(j) is int and 0 < j < len(q["points"]) - 1 for j in values)
        and values[0] < values[1],
        "two ordered interior indices required",
    )
    return list(values)


def assignments(pilot, second, radius):
    result = []
    for v in pilot:
        nearest = min(second, key=lambda p: (abs(p.y - v.y), p.index))
        result.append(nearest if abs(nearest.y - v.y) <= radius else None)
    return result


def pick(items, first, second):
    data = [items[0], items[first], items[second], items[-1]]
    return data if None not in data and len({x.index for x in data}) == 4 else None


def names(quad):
    return [q.index for q in quad] if quad else []


def independent(points, model):
    """Exact favorable line test on each triple, implemented with cross products.

    A slope cannot be negative. Keep denominators positive throughout.
    """
    low_n, low_d = 0, 1
    high_n, high_d = 0, 0
    for a in points:
        for b in points:
            n = a.y - b.y - 2 * (model["reference"] + model["limit"])
            d = a.x - b.x + 2 * model["u"]
            if d == 0:
                if n > 0:
                    return False
            elif d > 0:
                if n * low_d > low_n * d:
                    low_n, low_d = n, d
            elif not high_d or (-n) * high_d < high_n * (-d):
                high_n, high_d = -n, -d
            if high_d and high_n * low_d < low_n * high_d:
                return False
    return True


def score(quad, model):
    if quad is None:
        return dict(status="unavailable", floor=None)
    cert = contradiction(quad, **model)
    robust = not any(independent(sub, model) for sub in itertools.combinations(quad, 3))
    minimal = all(independent(sub, model) for sub in itertools.combinations(quad, 2))
    require(not cert["decisive"] or robust, "false certificate")
    return dict(
        status="decisive" if robust and minimal else "unpriced" if robust else "fits-after-loss",
        floor=cert["minimum_milli"],
    )


def population(q, first, aligned):
    """Outcomes by pair, not statistical replicates. Never sent to the policy."""
    stats = Counter()
    best = -1
    where = []
    model = q["model"]
    for a, b in itertools.combinations(range(1, len(first) - 1), 2):
        trial = score(pick(first, a, b), model)
        verdict = score(pick(aligned, a, b), model)
        stats["pairs"] += 1
        if trial["status"] == "decisive":
            stats["admissible"] += 1
            stats["repeat_" + verdict["status"]] += 1
            if verdict["status"] == "decisive" and verdict["floor"] > best:
                best = verdict["floor"]
                where = [a, b]
        elif verdict["status"] == "decisive":
            stats["repeat_only"] += 1
    return dict(
        counts=dict(stats), hindsight_maximum_floor=best if where else None, hindsight_add=where
    )


def settle(q, first, aligned, reply):
    selected = check(q, reply)
    if selected is None:
        return dict(action=dict(stop=True), outcome="abstain")
    a, b = selected
    original = pick(first, a, b)
    test = pick(aligned, a, b)
    witness = score(original, q["model"])
    fresh = score(test, q["model"])
    outcome = "unsupported" if witness["status"] != "decisive" else fresh["status"]
    return dict(
        action=reply,
        proposal=names(original),
        repeat=names(test),
        pilot=witness,
        held=fresh,
        outcome=outcome,
    )


def request(msg):
    print(canonical(msg), flush=True)
    raw = sys.stdin.buffer.readline(1025)
    require(len(raw) <= 1024 and raw.endswith(b"\n"), "invalid policy action")
    return decode(raw)


def session(key, acquire, respond, with_grid=False):
    raw = acquire(0)
    pilot = adc.window(key, adc.parse(key, raw)[0]) if key == "c3" else sweep(raw)
    q = question(key, pilot)
    action = decode(canonical(respond(decode(canonical(q)))))
    if check(q, action) is None and not with_grid:
        return dict(
            source=[sha(raw)], question=digest(q), answer=dict(action=action, outcome="abstain")
        )
    # Nothing above opens, measures, hashes or checks the second sweep.
    held = acquire(1)
    test = adc.window(key, adc.parse(key, held)[0]) if key == "c3" else sweep(held)
    require(len(test) >= 2 and identity(pilot) != identity(test), "same sweep or missing repeat")
    matched = assignments(pilot, test, q["matching_radius"])
    report = dict(
        source=[sha(raw), sha(held)], question=digest(q), answer=settle(q, pilot, matched, action)
    )
    if with_grid:
        report["population"] = population(q, pilot, matched)
        report["controls"] = {
            policy: settle(q, pilot, matched, choose(q, policy))
            for policy in ("largest", "spacing")
        }
    return report


def evaluate(path, *, policy="maximin", local=None, stdio=False, grid=False, saved=None):
    if saved is not None:
        require(
            type(saved) is dict
            and saved.get("format") == FORMAT
            and type(saved.get("grid")) is bool
            and saved.get("grid") == grid
            and type(saved.get("reports")) is dict,
            "wrong challenge receipt",
        )
    reports = {}
    for key in ("loop",) if local else ("loop", "c3"):
        if local:

            def acquire(k):
                return read_file(local[k])
        else:
            archive = adc.Converters(key, path)

            def acquire(k):
                return archive.get(adc.FILES[key][k])

        def respond(q):
            if saved is not None:
                row = saved["reports"].get(key)
                require(
                    type(row) is dict and type(row.get("answer")) is dict, "missing policy trial"
                )
                return row["answer"].get("action")
            return request(q) if stdio else choose(q, policy)

        reports[key] = session(key, acquire, respond, grid)
    return dict(format=FORMAT, grid=grid, armed=False, reports=reports)


def verify_grid(reports, path):
    """Rebuild the census with rational slope intervals and fresh reference matching."""
    from functools import lru_cache

    from tools.field_linear import can_fit

    for key, report in reports.items():
        archive = adc.Converters(key, path)
        first, repeat = [
            adc.window(key, adc.parse(key, archive.get(name))[0]) for name in adc.FILES[key]
        ]
        model = adc.MODEL[key]

        @lru_cache(maxsize=150000)
        def fits(group):
            return can_fit(group, model["u"], model["limit"] + model["reference"])

        def passes(points):
            return (
                points is not None
                and all(fits(g) for g in itertools.combinations(points, 2))
                and not any(fits(g) for g in itertools.combinations(points, 3))
            )

        counts = Counter()
        best = -1
        pair = []
        for i, j in itertools.combinations(range(1, len(first) - 1), 2):
            quad = [first[0], first[i], first[j], first[-1]]
            other = adc.find(repeat, [p.y for p in quad], 150000 if key == "c3" else 0)
            before, after = passes(quad), passes(other)
            counts["pairs"] += 1
            if before:
                counts["admissible"] += 1
                if after:
                    counts["repeat_decisive"] += 1
                    value = contradiction(other, **model)["minimum_milli"]
                    if value > best:
                        best, pair = value, [i, j]
                else:
                    # For these two archives every admissible proposal has four matches.
                    require(
                        other is not None
                        and any(fits(g) for g in itertools.combinations(other, 3)),
                        "unexpected reason for nontransfer",
                    )
                    counts["repeat_fits-after-loss"] += 1
            elif after:
                counts["repeat_only"] += 1
        fits.cache_clear()
        require(
            report["population"]
            == dict(
                counts=dict(counts),
                hindsight_add=pair,
                hindsight_maximum_floor=best if pair else None,
            ),
            "rational census mismatch",
        )


def audit():
    """Bind this retrospective comparison to the two original sealed choices."""
    saved = read(ROOT / "adc/challenge.json")
    require(
        digest(saved) == "da50bfdb8b9875ef2475337e1bd0051f7bb5c1341911866f6eeb8e43636768c4",
        "changed converter comparison",
    )
    plans = read(ROOT / "adc/discovery.json")["plans"]
    held = read(ROOT / "adc/verification.json")["results"]
    for key, report in saved["reports"].items():
        plan, follow = plans[key], held[key]
        a = report["answer"]
        proposal = plan["witness"]["selection"]
        repeat = follow["test"]
        require(
            report["source"] == [plan["file"], follow["file"]]
            and plan["file"] != follow["file"]
            and a["proposal"] == proposal
            and a["action"]["add"] == [p - proposal[0] for p in proposal[1:-1]]
            and a["repeat"] == repeat["index"]
            and a["outcome"] == "decisive"
            and a["pilot"]["floor"] == plan["independent"]["minimum_milli"]
            and a["held"]["floor"] == repeat["minimum_milli"],
            "different study choices",
        )
        c = report["population"]["counts"]
        require(
            c["pairs"] == plan["witness"]["searches"]
            and c["pairs"] == (plan["menu"] - 2) * (plan["menu"] - 3) // 2
            and c["admissible"] >= plan["witness"]["proven"]
            and c["admissible"] == c["repeat_decisive"] + c["repeat_fits-after-loss"]
            and c["repeat_only"] <= c["pairs"] - c["admissible"]
            and all(v["outcome"] == "unsupported" for v in report["controls"].values()),
            "inconsistent comparison counts",
        )
    return saved


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    src.add_argument("--local", type=Path, nargs=2, metavar=("CALIBRATION", "REPEAT"))
    actions = p.add_mutually_exclusive_group()
    actions.add_argument("--policy", choices=("maximin", "spacing", "largest"))
    actions.add_argument("--stdio", action="store_true")
    actions.add_argument("--check", type=Path)
    p.add_argument("--grid", action="store_true")
    p.add_argument("--out", type=Path)
    o = p.parse_args()
    require(not (o.check and o.out), "check mode cannot write")
    if o.local:
        require(
            not o.out or (o.out.resolve() not in {v.resolve() for v in o.local}),
            "do not replace input",
        )
    saved = read(o.check) if o.check else None
    if o.check:
        require(
            type(saved) is dict and type(saved.get("grid")) is bool, "expected challenge receipt"
        )
        require(not o.grid or saved["grid"], "missing comparison grid")
    result = evaluate(
        o.from_dir,
        policy=o.policy or "maximin",
        local=o.local,
        stdio=o.stdio,
        grid=saved["grid"] if saved is not None else o.grid,
        saved=saved,
    )
    if saved is not None:
        require(digest(result) == digest(saved), "different policy trial")
    if o.out:
        publish(o.out, result)
    print(canonical(dict(stage="done", receipt=digest(result), reports=result["reports"])))


if __name__ == "__main__":
    main()
