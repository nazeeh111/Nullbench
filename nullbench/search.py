"""Range-guided search, exact shared test selection and suite replay."""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
from math import isclose

from .forest import Response, atlas
from .model import Tone, digest, load_case, observe, require


def runs(values, recipe, verdict):
    return [(a, b) for a, b, v in values["ranges"][recipe] if v == verdict]


def points(spec, table, ref):
    """One cheapest representative per build coverage mask.

    At any frequency the tests with identical cost profiles and coverage
    are interchangeable. Each constant-mask segment ends at its cheapest
    frequency because both settling and acquisition times are monotone.
    """
    winners = {}
    for r in spec.recipes:
        events = {}
        for i, record in enumerate([ref] + table):
            for a, b in runs(record, r.name, "pass" if not i else "fail"):
                for hz in (a, b + 1):
                    events[hz] = events.get(hz, 0) ^ (1 << i)
        active = 0
        for x in sorted(events):
            if active & 1 and active >> 1:
                t = Tone(x - 1, r.name)
                mask = active >> 1
                if mask not in winners or spec.key(t) < spec.key(winners[mask]):
                    winners[mask] = t
            active ^= events[x]
        require(active == 0, "unclosed coverage interval")
    return winners


def cover(spec, choices):
    """Exact weighted cover. Branch on the uncovered column with fewest options."""
    target = 0
    for m in choices:
        target |= m
    require(target.bit_count() <= 200, "split cover task into smaller batches")
    bybit = {
        1 << i: [m for m in choices if m & (1 << i)]
        for i in range(target.bit_length())
        if target & (1 << i)
    }

    @lru_cache(None)
    def best(todo):
        if not todo:
            return 0, ()
        require(best.cache_info().misses <= 500000, "exact cover search budget exceeded")
        pivot = min((k for k in bybit if k & todo), key=lambda k: len(bybit[k]))
        options = []
        for m in bybit[pivot]:
            price, tail = best(todo & ~m)
            options.append((price + spec.cost(choices[m]), tuple(sorted((m, *tail)))))
        return min(
            options,
            key=lambda v: (v[0], len(v[1]), tuple(sorted(spec.key(choices[m]) for m in v[1]))),
        )

    cost, masks = best(target)
    return cost, sorted((choices[m] for m in masks), key=spec.key), best.cache_info().misses


def cheaper_count(spec, tone):
    cost = spec.cost(tone)
    count = 0
    for r in spec.recipes:
        for b in spec.bands:
            lo, hi = b.lo, b.hi + 1
            while lo < hi:
                m = (lo + hi) // 2
                if spec.cost(Tone(m, r.name)) < cost:
                    hi = m
                else:
                    lo = m + 1
            count += b.hi + 1 - lo
    return count


def binding(spec, ref):
    return digest({"spec": asdict(spec), "reference": ref})


def verify_point(s, net, response, t):
    obs = observe(s, net, t)
    g = response.gain(t.hz)
    require(isclose(obs["gain"], g, abs_tol=1e-10, rel_tol=1e-8), f"solver disagreement at {t.hz}")
    obs["forest_gain"] = g
    return obs


def replay(data, suite, net):
    """Consumer intentionally depends on neither the discovery table nor build IDs."""
    s, ref, _ = load_case(data)
    require(
        suite["format"] == "nullbench-suite/1" and suite["binding"] == binding(s, ref),
        "suite belongs to a different contract or control",
    )
    require(suite["legacy"] == [t.to_dict() for t in s.legacy], "legacy tests changed")
    tests = s.legacy + tuple(Tone(**t) for t in suite["added"])
    require(len(tests) == len(set(tests)), "duplicate regression")
    rows = [observe(s, net, t) for t in tests]
    verdict = (
        "fail"
        if any(r["verdict"] == "fail" for r in rows)
        else "pass"
        if all(r["verdict"] == "pass" for r in rows)
        else "uncertain"
    )
    return {"verdict": verdict, "readings": rows}


def analyze(data):
    s, ref, builds = load_case(data)
    reference = Response.from_net(ref)
    control = atlas(s, reference)
    require(
        all(verify_point(s, ref, reference, t)["verdict"] == "pass" for t in s.legacy),
        "reference fails legacy",
    )
    # Restrict decision to cases where the control robustly passes all allowed tones.
    require(
        all(v == "pass" for rows in control["ranges"].values() for _, _, v in rows),
        "reference not conforming on the grid including guard",
    )
    records = {}
    eligible = []
    solvers = {}
    for name, net in sorted(builds.items()):
        response = Response.from_net(net)
        old = [verify_point(s, net, response, t) for t in s.legacy]
        status = (
            "legacy_failure"
            if any(p["verdict"] == "fail" for p in old)
            else "legacy_uncertain"
            if any(p["verdict"] != "pass" for p in old)
            else "eligible"
        )
        item = records[name] = {"net_id": digest(net), "legacy": old, "status": status}
        if status != "eligible":
            continue
        solvers[name] = response
        item["proof"] = atlas(s, response)
        # The original tests must have the same status by exact and numerical analysis.
        for t in s.legacy:
            require(
                any(a <= t.hz <= b for a, b in runs(item["proof"], t.recipe, "pass")),
                "ambiguous legacy boundary",
            )
        eligible.append(name)
    choices = points(s, [records[n]["proof"] for n in eligible], control)
    price, selected, states = cover(s, choices)
    selected_set = set(selected)
    catalogue = []
    for mask, t in sorted(choices.items(), key=lambda x: s.key(x[1])):
        hit = [name for i, name in enumerate(eligible) if mask >> i & 1]
        catalogue.append({**s.describe(t), "catches": hit, "selected": t in selected_set})
    for i, name in enumerate(eligible):
        item = records[name]
        options = [t for m, t in choices.items() if m >> i & 1]
        if not options:
            uncertain = any(
                v == "uncertain" for rows in item["proof"]["ranges"].values() for _, _, v in rows
            )
            item["status"] = "unresolved" if uncertain else "conforming_on_grid"
            continue
        t = min(options, key=s.key)
        obs = verify_point(s, builds[name], solvers[name], t)
        comparison = verify_point(s, ref, reference, t)
        require(
            obs["verdict"] == "fail" and comparison["verdict"] == "pass",
            "counterexample did not replicate",
        )
        item.update(
            status="counterexample",
            witness=obs,
            control_gain=comparison["gain"],
            cheaper_excluded=cheaper_count(s, t),
            caught_by=[q.to_dict() for q in selected if q in options],
        )
    suite = {
        "format": "nullbench-suite/1",
        "binding": binding(s, ref),
        "legacy": [t.to_dict() for t in s.legacy],
        "added": [t.to_dict() for t in selected],
    }
    require(replay(data, suite, ref)["verdict"] == "pass", "bad reference replay")
    for name, net in sorted(builds.items()):
        item = records[name]
        item["after"] = replay(data, suite, net)["verdict"]
        if item["status"] == "counterexample":
            require(item["after"] == "fail", "suite missed its own counterexample")
            for tone in selected:
                verify_point(s, net, solvers[name], tone)
    return {
        "format": "nullbench-report/1",
        "evidence": "model",
        "contract": s.name,
        "input_id": digest(data),
        "catalogue_size": s.size,
        "control": control,
        "builds": records,
        "selection": {
            "total_us": price,
            "states": states,
            "standalone_us": sum(
                x["witness"]["cost_us"] for x in records.values() if "witness" in x
            ),
            "choices": catalogue,
        },
        "suite": suite,
    }
