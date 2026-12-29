"""Reproduce the external bandwidth study, prove early crossings and pool retests."""

from __future__ import annotations

import argparse
import math
import sys
from collections import Counter, defaultdict
from dataclasses import asdict
from fractions import Fraction as F
from itertools import combinations
from pathlib import Path

from nullbench.forest import Response, poly
from nullbench.model import Tone, canonical, digest, read, require, voltage
from nullbench.plan import compile_plan, verify_plan
from nullbench.reserve import certify
from nullbench.search import binding, cover, replay
from nullbench.storage import put_once
from tools.crossing import (
    DF,
    REFERENCE,
    ROOT,
    RULES,
    axis,
    circuit,
    menu,
    population,
    screen,
    verify_locked,
)
from tools.crossing_spice import run_all, waves

SUMMARY = "coverage.json"
EPS = 1e-12


def thresholds(net):
    return {"weaver": abs(voltage(net, 1)) / math.sqrt(2), "circuitci": DF}


def continuous(net, r):
    """Certify existence or absence of an early crossing, including between grid points."""
    t = thresholds(net)
    require(certify([(r.q, True)], 1, 1605)[1] is None, "pole in relevant interval")
    result = {}
    for name, target in t.items():
        x0 = RULES[name]["lo"]
        end = 1580 if name == "weaver" else 1400
        require(abs(voltage(net, x0)) > target + EPS, "response starts below threshold")
        leaves, w = certify([(r.above(F(str(target + EPS))), True)], x0, end)
        if w is not None:
            h = F(w)
            require(
                poly(r.above(F(str(target - EPS))), h * h) < 0
                and abs(voltage(net, float(h))) < target - EPS,
                "inconclusive early case",
            )
            result[name] = dict(early=True, below_hz=w)
        else:
            if name == "weaver":
                require(poly(r.above(F(str(target - EPS))), 1605**2) < 0, "upper crossing missing")
            result[name] = dict(early=False, leaves=leaves)
    return result


def menu_table(net, r, ref, spec):
    """Independently enumerate settings using the magnitude polynomials."""
    low = min(thresholds(net).values())
    high = max(thresholds(REFERENCE).values())
    distance = [min(low - r.gain(h), ref.gain(h) - high) for h in range(99, 1400)]
    for name, radius in [("nominal", 0), ("bounded", 1)]:
        options = []
        for recipe in spec.recipes:
            u = recipe.guard * (1 + radius)
            below = tuple(-v for v in r.above(F(str(low - u - EPS))))
            above = ref.above(F(str(high + u + EPS)))
            conditions = [(below, True), (above, True), (r.q, True), (ref.q, True)]
            for h in range(100, 1400 - radius):
                i = h - 99
                if distance[i] <= u:
                    continue
                if radius and (
                    min(distance[i - 1], distance[i + 1]) <= u
                    or certify(conditions, h - 1, h + 1)[1] is not None
                ):
                    continue
                options.append(Tone(h, recipe.name))
        yield name, options


def pooled(spec, by_tone):
    """Each independent group is checked a second time by subset enumeration."""
    groups = defaultdict(dict)
    for tone, labels in by_tone.items():
        # Do not assume that traps from different frequency intervals are disjoint.
        # Require this as an observed property of every possible covering setting.
        groups_hit = {int(k.split("-")[0][1:]) for k in labels}
        require(len(groups_hit) == 1, "need joint solver for overlaps")
        groups[groups_hit.pop()][tone] = labels
    proof = []
    tests = []
    total = 0
    for group, table in sorted(groups.items()):
        ids = sorted(set().union(*table.values()))
        masks = {}
        for tone, labels in sorted(table.items(), key=lambda x: spec.key(x[0])):
            m = sum(1 << ids.index(k) for k in labels)
            masks.setdefault(m, tone)
        allbits = (1 << len(ids)) - 1
        price, selected, states = cover(spec, masks)
        union = 0
        for t in selected:
            union |= sum(1 << ids.index(k) for k in table[t])
        require(union == allbits, "incomplete joint coverage")
        # Even with the lowest possible price per test, a larger set cannot beat this total.
        costs = {m: spec.cost(t) for m, t in masks.items()}
        sizes = price // min(costs.values())
        tried = 0
        for n in range(1, sizes + 1):
            for subset in combinations(costs, n):
                bill = sum(costs[m] for m in subset)
                if bill >= price:
                    continue
                tried += 1
                bits = 0
                for m in subset:
                    bits |= m
                require(bits != allbits, "cheaper pooled regression")
        selected = sorted(selected)
        proof.append(
            dict(
                interval=group,
                builds=ids,
                commands=len(table),
                distinct_sets=len(masks),
                tests=[dict(**t.to_dict(), hits=sorted(table[t])) for t in selected],
                explored_states=states,
                cheaper_subsets_excluded=tried,
                price_us=price,
            )
        )
        tests.extend(selected)
        total += price
    return dict(
        cost_us=total,
        tests=[t.to_dict() for t in tests],
        groups=proof,
        alternatives=sum(len(x["builds"]) for x in proof),
    )


def spot_case(d):
    """Extra gain checks only. No phase, 1 Hz stimulus or sweep inferred from this profile."""
    config = asdict(menu())
    config.update(
        name="bandwidth",
        title="Low-pass supplemental gain checks",
        bands=[
            dict(label="onekhz", lo=1000, hi=1000, minimum=DF, maximum=10 ** (-1 / 20)),
            dict(label="beforelimit", lo=1001, hi=1399, minimum=DF, maximum=20),
        ],
        legacy=[dict(hz=1000, recipe="fine")],
    )
    return dict(
        format="nullbench/1",
        spec=config,
        reference=REFERENCE,
        builds={d["selected"]: d["detail"]["candidate"]["circuit"]},
    )


def batches(case, s, suite, mode):
    from nullbench.emulator import demonstration_profile
    from nullbench.rp import MAX_RECORDS, validate

    fixed = sum(s.recipe(t.recipe).records for t in s.legacy)
    cap = MAX_RECORDS - fixed
    chunks = []
    used = 0
    for tone in suite["added"]:
        quantity = s.recipe(tone["recipe"]).records
        require(0 < quantity <= cap, "one fixture setting exceeds the budget")
        if not chunks or used + quantity > cap:
            chunks.append([])
            used = 0
        chunks[-1].append(tone)
        used += quantity
    parts = []
    for i, subset in enumerate(chunks, 1):
        partial = {**suite, "added": subset}
        plan = compile_plan(case, partial)
        validate(plan, demonstration_profile(plan), False)
        name = f"{mode}-part{i}.plan.json"
        parts.append(
            dict(
                file=name,
                id=plan["id"],
                cost_us=sum(t["cost_us"] for t in plan["fixed"]),
                records=sum(t["records"] for t in plan["fixed"]),
                added=subset,
            )
        )
        yield name, plan
    require([t for part in parts for t in part["added"]] == suite["added"], "lost probe")
    yield (
        mode + "-batches.json",
        dict(
            format="nullbench-batches/1",
            suite_id=digest(suite),
            max_records=MAX_RECORDS,
            all_parts_required=True,
            parts=parts,
            cost_us=sum(part["cost_us"] for part in parts),
        ),
    )


def plans(d, data):
    from nullbench.model import load_case

    case = spot_case(d)
    s, ref, builds = load_case(case)
    yield "supplement.json", case
    item = d["records"][d["selected"]]
    for mode in ("nominal", "bounded"):
        t = item[mode]
        point = Tone(t["hz"], t["recipe"])
        single = compile_plan(case, witness=point)
        verify_plan(single)
        require(single["fixed"][-1]["cost_us"] == t["cost_us"], "different setting cost")
        yield mode + ".plan.json", single
        suite = dict(
            format="nullbench-suite/1",
            binding=binding(s, ref),
            legacy=[t.to_dict() for t in s.legacy],
            added=data[mode]["tests"],
        )
        require(replay(case, suite, ref)["verdict"] == "pass", "control blocked")
        require(replay(case, suite, builds[d["selected"]])["verdict"] == "fail", "missed model")
        yield mode + ".suite.json", suite
        yield from batches(case, s, suite, mode)


def analysis(d):
    s = menu()
    ref = Response.from_net(REFERENCE)
    require(not any(v["early"] for v in continuous(REFERENCE, ref).values()), "reference too early")
    counts = Counter()
    outcomes = {}
    sets = {mode: defaultdict(set) for mode in ("nominal", "bounded")}
    param = dict(population())
    require(
        d["screens"] == RULES and d["population"] == len(param) == len(d["records"]),
        "unexpected population",
    )
    for key, row in d["records"].items():
        p = param[key]
        require(p == row["parameters"], "alternative changed")
        net = circuit(p)
        r = Response.from_net(net)
        if row["state"] == "legacy_blocked":
            require(not all(x["passed"] for x in row["sampled"].values()), "unjustified exclusion")
            counts["legacy_blocked"] += 1
            continue
        require(all(x["passed"] for x in row["sampled"].values()), "not a joint pass")
        early = continuous(net, r)
        n = sum(a["early"] for a in early.values())
        status = ("neither_early", "one_early", "both_early")[n]
        counts[status] += 1
        detail = {"continuous": early}
        for mode, tone_list in menu_table(net, r, ref, s):
            require(bool(tone_list) == bool(row[mode]), "different finding")
            detail[mode] = len(tone_list)
            if tone_list:
                expected = row[mode]
                require(
                    n == 2
                    and Tone(expected["hz"], expected["recipe"]) in tone_list
                    and min(map(s.cost, tone_list)) == expected["cost_us"],
                    "different minimum",
                )
                for tone in tone_list:
                    sets[mode][tone].add(key)
        outcomes[key] = detail
    data = {name: pooled(s, buckets) for name, buckets in sets.items()}
    return dict(
        format="nullbench-crossing-cover/1",
        study_id=digest(d),
        counts=dict(counts),
        cases=outcomes,
        **data,
    )


def save_all(root=ROOT, check=False, full=False):
    d = read(root / "study.json")
    require(verify_locked()["protocol"] == d["protocol"], "changed protocol")
    run_all(root, check=True)
    data = analysis(d) if full or not check else read(root / SUMMARY)
    require(data["study_id"] == digest(d), "inconsistent follow-up")
    for name, obj in [(SUMMARY, data), *plans(d, data)]:
        path = root / name
        if not check:
            put_once(path, (canonical(obj) + "\n").encode())
        require(digest(read(path)) == digest(obj), "modified " + name)
    return data


def read_rule(folder, prefix, name):
    series = waves((folder / f"{prefix}-{name}.raw").read_text())
    requested = axis(RULES[name])
    require(
        len(series) == len(requested)
        and all(math.isclose(h, t, rel_tol=1e-10) for (h, _), t in zip(series, requested)),
        "wrong original grid",
    )
    return series


def regrade(folder, prefix, mode, root=ROOT, selection=None):
    """Replay any matching pair of original sweeps and a single additional setting."""
    from nullbench.model import slug

    slug(prefix)
    require(mode in ("original", "bounded", "nominal"), "unknown amendment")
    grids = {k: read_rule(folder, prefix, k) for k in RULES}
    for h, z in grids["circuitci"]:
        h0, z0 = min(grids["weaver"], key=lambda v: abs(h - v[0]))
        require(math.isclose(h, h0, rel_tol=1e-10) and abs(z - z0) < 1e-7, "incompatible sweeps")
    old = {k: screen(k, q) for k, q in grids.items()}
    original = all(x["passed"] for x in old.values())
    result = dict(original=old, original_pass=original, amendment=mode, source="AC simulation")
    if mode == "original":
        return dict(**result, decision="pass" if original else "fail")
    d = read(root / "study.json")
    selected = selection or d["selected"]
    require(
        selected in d["records"] and d["records"][selected].get(mode), "no such decisive setting"
    )
    row = d["records"][selected][mode]
    point = waves((folder / f"{prefix}-{mode}.raw").read_text())
    require(len(point) == 1 and abs(point[0][0] - row["hz"]) < 1e-9, "wrong additional point")
    after = {k: screen(k, sorted(q + point, key=lambda t: t[0])) for k, q in grids.items()}
    v = abs(point[0][1])
    u = row["guard"]
    targets = [DF, abs(grids["weaver"][0][1]) / math.sqrt(2)]
    if not original or v + u < min(targets):
        verdict = "fail"
    elif all(x["passed"] for x in after.values()) and v - u >= max(targets):
        verdict = "pass"
    else:
        verdict = "uncertain"
    return dict(**result, after=after, gain=v, guard=u, hz=row["hz"], decision=verdict)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    p.add_argument(
        "--full", action="store_true", help="recompute every continuous screen and set cover"
    )
    p.add_argument(
        "--replay", metavar="PREFIX", help="read raw AC sweeps and return acceptance exit status"
    )
    p.add_argument("--folder", type=Path)
    p.add_argument("--selection", help="replay a specific menu choice from the bandwidth study")
    p.add_argument("--mode", choices=["original", "nominal", "bounded"], default="bounded")
    opt = p.parse_args()
    if opt.replay:
        result = regrade(opt.folder or opt.root, opt.replay, opt.mode, opt.root, opt.selection)
        print(canonical(result))
        return {"pass": 0, "fail": 1, "uncertain": 3}[result["decision"]]
    data = save_all(opt.root, opt.check, opt.full)
    print(data["counts"])
    for name in ("nominal", "bounded"):
        a = data[name]
        print(name, a["alternatives"], len(a["tests"]), a["cost_us"], a["tests"])
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        StopIteration,
        AttributeError,
    ) as error:
        print(f"Invalid evidence. {error}", file=sys.stderr)
        raise SystemExit(2) from error
