"""Choose one setting that keeps rejecting after an observed failure.

Unlike initial discovery, a repeat can use a purchased setting. The
installed checks must still be run and passed in each lab. Nothing here
can authorize a device or promote an observation to a field result.
"""

from __future__ import annotations

from fractions import Fraction as F

from nullbench.forest import Response
from nullbench.model import Tone, digest, require
from tools.fixed_trace import check_for_all
from tools.inverse import compatible, frac
from tools.next_probe import (
    analyze,
    bounds_menu,
    choose,
    context,
    grade,
    has,
    infer,
    meet,
    point_as_record,
    price,
)

FORMAT = "nullbench-repeatability/1"


def setup(data):
    s, ref, installed, rows, domain = context(data)
    observed = analyze(data)
    require(
        observed["status"] == "observed_failure",
        "repeatability requires a new measured failure and passing originals",
    )
    first = Tone(observed["action"]["hz"], observed["action"]["recipe"])
    drift = data["source_hz"]
    safe = bounds_menu(s, Response.from_net(ref), drift, True)
    # This smaller result needs no single-resonator hypothesis. At the
    # very same physical frequency, add the old measurement disk, future
    # acquisition error and future grading guard by the triangle inequality.
    direct = []
    needs_check = []
    for t, x, y, u, status in rows:
        b = s.band(t.hz)
        if t in installed:
            if drift or grade(b, x, y, u + 2 * frac(s.recipe(t.recipe).guard)) != "pass":
                needs_check.append(t.to_dict())
        elif not drift:
            for recipe in s.recipes:
                option = Tone(t.hz, recipe.name)
                if option in installed or not has(safe, option):
                    continue
                if grade(b, x, y, u + 2 * frac(recipe.guard)) == "fail":
                    direct.append(option)
    direct = min(direct, key=s.key, default=None)
    states, _, nominal = infer(s, ref, rows, domain, data["mode"])
    require(not nominal, "a reference compatible with a guarded rejection cannot serve as control")
    return s, ref, installed, states, safe, first, direct, needs_check


def certificate(data, limit=24):
    require(type(limit) is int and 1 <= limit <= 64, "invalid search limit")
    s, ref, installed, states, safe, first, direct, needs = setup(data)
    drift = data["source_hz"]
    result = dict(
        format=FORMAT,
        input_id=digest(data),
        limit=limit,
        observed=price(s, first),
        direct=price(s, direct),
        prerequisites_to_recheck=needs,
        status="open",
        best=None,
        floor_us=None,
        obstruction=None,
        attempts=[],
        cuts=[],
    )
    if not states:
        result["status"] = "outside_model"
        return result
    menu = safe
    cuts = result["cuts"]

    def cut(link, p):
        nonlocal menu
        forced = bounds_menu(s, link.response(p), drift, False, safe)
        cuts.append(point_as_record(ref, link, p, forced))
        menu = meet(menu, forced)

    for state in states:
        if state.example is not None:
            cut(state.link, state.example)
    if not cuts:
        return result

    def test(t):
        outcome, link, point, nodes = check_for_all(states, s, [t], drift)
        result["attempts"].append(dict(test=t.to_dict(), status=outcome, visits=nodes))
        if outcome == "possible":
            cut(link, point)
            require(not has(menu, t), "escape did not eliminate test")
        return outcome

    # Before minimizing time, test whether the observed setting itself
    # admits a repeat that could overlap the acceptance band.
    best = direct
    if has(menu, first):
        outcome = test(first)
        if outcome == "empty" and (best is None or s.key(first) < s.key(best)):
            best = first
    skip = set()
    for turn in range(limit):
        t = choose(s, menu, set(installed) | skip)
        if t is None or (best is not None and s.cost(best) <= s.cost(t)):
            break
        if skip and turn % 2:
            a, b = next(pair for pair in menu[t.recipe] if pair[0] <= t.hz <= pair[1])
            center = Tone((a + b) // 2, t.recipe)
            if center not in installed and center not in skip:
                t = center
        verdict = test(t)
        if verdict == "empty":
            if best is None or s.key(t) < s.key(best):
                best = t
            skip.add(t)
        if verdict == "open":
            skip.add(t)
    floor = choose(s, menu, installed)
    result.update(
        obstruction=next((i for i, q in enumerate(cuts) if not has(q["forced"], first)), None),
        best=price(s, best),
        floor_us=s.cost(floor) if floor else None,
    )
    if floor is None:
        require(best is None, "a direct guarantee contradicts the price witnesses")
        result["status"] = "impossible"
    elif best is not None:
        require(s.cost(best) >= s.cost(floor), "contradictory lower bound")
        result["status"] = "optimal" if s.cost(best) == s.cost(floor) else "bounded"
    return result


def verify(data, result):
    require(result["format"] == FORMAT and result["input_id"] == digest(data), "wrong repeat study")
    s, ref, installed, states, safe, first, direct, needs = setup(data)
    require(
        result["observed"] == price(s, first)
        and result["direct"] == price(s, direct)
        and result["prerequisites_to_recheck"] == needs,
        "changed direct evidence",
    )
    cuts = result["cuts"]
    require(not result["best"] or cuts, "no evidence for the inferred repeat")
    menu = safe
    lookup = {q.link.name: q for q in states}
    for cut in cuts:
        state = lookup[cut["site"]]
        q = tuple(map(F, cut["values"]))
        require(
            len(q) == 3
            and all(a <= p <= b for p, (a, b) in zip(q, state.domain.bounds()))
            and compatible(q, state.tests),
            "invalid example for the repeat",
        )
        forced = bounds_menu(s, state.link.response(q), data["source_hz"], False, safe)
        require(
            digest(cut) == digest(point_as_record(ref, state.link, q, forced)),
            "altered repeat witness",
        )
        menu = meet(menu, forced)
    obstruction = next((i for i, v in enumerate(cuts) if not has(v["forced"], first)), None)
    require(result["obstruction"] == obstruction, "wrong hazard example")
    floor = choose(s, menu, installed) if cuts else None
    require(result["floor_us"] == (s.cost(floor) if floor else None), "invalid repeat lower bound")
    status = "outside_model" if not states else ("impossible" if cuts and not floor else "open")
    candidate = result["best"]
    if candidate:
        t = Tone(candidate["hz"], candidate["recipe"])
        require(
            t not in installed
            and floor
            and has(menu, t)
            and price(s, t) == candidate
            and s.cost(t) >= s.cost(floor),
            "invalid repeat price or guard",
        )
        require(
            t == direct or check_for_all(states, s, [t], data["source_hz"])[0] == "empty",
            "an allowed repeat could escape",
        )
        status = "optimal" if s.cost(t) == s.cost(floor) else "bounded"
    require(status == result["status"], "unsupported repeat claim")


def preferred(result):
    choices = [c for c in [result["direct"], result["best"]] if c]
    return min(choices, key=lambda c: (c["cost_us"], -c["hz"], c["recipe"]), default=None)
