"""A fixed-suite proof and experimental decision for a partially observed unit.

A finite set of *explicit circuits consistent with the observations* gives a
lower bound on cost. To accept the bound we also rule out an adversarial
realization anywhere in the continuous set that could evade every purchase.
"""

from __future__ import annotations

import itertools
from fractions import Fraction as F

from nullbench.model import Tone, digest, require
from tools import covering
from tools.inverse import compatible, frac
from tools.next_probe import (
    analyze,
    bounds_menu,
    challenge,
    choose,
    context,
    directions,
    distinguish,
    exclude_cell,
    harder,
    has,
    infer,
    meet,
    miss_tests,
    point_as_record,
    price,
    window_constraint,
)


def menu_rows(cuts, seen):
    """Remove previously purchased commands from both price and feasibility."""
    results = {}
    for i, row in enumerate(cuts):
        record = {}
        for recipe, intervals in row["forced"].items():
            blocked = sorted(t.hz for t in seen if t.recipe == recipe)
            out = []
            for a, b in intervals:
                for h in blocked:
                    if a <= h <= b:
                        if a < h:
                            out.append([a, h - 1, "fail"])
                        a = h + 1
                if a <= b:
                    out.append([a, b, "fail"])
            record[recipe] = out
        results[str(i)] = record
    return results


def prove_price(data, s, cuts, seen):
    refuters = menu_rows(cuts, seen)
    for i, row in refuters.items():
        if not any(row.values()):
            return dict(obstruction=int(i))
    proof = covering.optimize(s, refuters, refuters, limit=12000)
    require(
        covering.verify(data["spec"], refuters, refuters, proof) == proof["minimum_us"],
        "cover cost mismatch",
    )
    return proof


def possible_miss(state, s, tones, radius, cap=95):
    """Look for one unit evading ALL the additional measurements simultaneously."""
    if len(tones) == 1:
        t = tones[0]
        return challenge(state, s.band(t.hz), 2 * frac(s.recipe(t.recipe).guard), t.hz, radius, cap)

    def levels(t):
        guard = 2 * frac(s.recipe(t.recipe).guard)
        b = s.band(t.hz)
        yield frac(b.maximum) + guard, False
        if frac(b.minimum) > guard:
            yield frac(b.minimum) - guard, True

    def at_offsets(offsets):
        necessary = [
            test
            for t, d in zip(tones, offsets, strict=True)
            for test in miss_tests(
                state.link, s.band(t.hz), 2 * frac(s.recipe(t.recipe).guard), t.hz + d
            )
        ]
        decision, pt, n = exclude_cell(state.box, state.tests, necessary, cap)
        if decision == "possible":
            pt = harder(state, tuple(necessary), pt)
        return decision, pt, n

    if not radius:
        return at_offsets([0] * len(tones))
    # Each source may move independently. Relax all the source windows
    # simultaneously before splitting. Nobody gets to choose a new DUT.
    # The offset product is only used for a concrete obstruction.
    visits = 0
    coeffs = [[directions(state.link, g, side) for g, side in levels(t)] for t in tones]
    queue = [[(F(t.hz), F(radius)) for t in tones]]
    steps = 0
    while queue:
        sub = queue.pop()
        steps += 1
        tests = [
            window_constraint(p, state.box, h, d)
            for (h, d), group in zip(sub, coeffs, strict=True)
            for p in group
        ]
        outcome, point, n = exclude_cell(state.box, state.tests, tests, min(11, cap))
        visits += n
        if outcome == "empty":
            continue
        if steps == 1:
            offsets = itertools.islice(
                itertools.product((0, radius, -radius), repeat=len(tones)), 12
            )
        else:
            offsets = [tuple(h - t.hz for t, (h, _) in zip(tones, sub, strict=True))]
        for raw in offsets:
            verdict, point, n = at_offsets(raw)
            visits += n
            if verdict == "possible":
                return "possible", point, visits
        if steps >= 40 or visits >= cap * 6:
            return "open", None, visits
        index = max(range(len(sub)), key=lambda j: sub[j][1])
        h, d = sub[index]
        for center in [h - d / 2, h + d / 2]:
            other = list(sub)
            other[index] = (center, d / 2)
            queue.append(other)
    return "empty", None, visits


def check_for_all(states, s, tones, radius):
    used = 0
    uncertain = False
    for st in states:
        status, point, n = possible_miss(st, s, tones, radius)
        used += n
        if status == "possible":
            require(compatible(point, st.tests), "contradictory counterexample")
            return status, st.link, point, used
        uncertain |= status == "open"
    return ("open" if uncertain else "empty"), None, None, used


def trial_set(data, report, states, s, seen, max_rounds):
    cuts = report["cuts"]
    history = []
    for step in range(max_rounds + 1):
        proof = prove_price(data, s, cuts, seen)
        if "obstruction" in proof:
            return dict(status="impossible", obstruction=proof["obstruction"], steps=history)
        tones = [Tone(**t) for t in proof["tests"]]
        lower = proof["minimum_us"]
        if step == max_rounds or len(tones) > 10:
            return dict(status="open", lower_us=lower, bound=proof, steps=history)
        if (
            len(tones) == 1
            and report["status"] == "guaranteed"
            and report["action"]["cost_us"] == lower
        ):
            return dict(
                status="optimal",
                tests=[report["action"]],
                cost_us=lower,
                lower_us=lower,
                bound=proof,
                steps=history,
            )
        status, link, point, count = check_for_all(states, s, tones, data["source_hz"])
        history.append(dict(tests=proof["tests"], cost_us=lower, nodes=count, result=status))
        if status == "empty":
            return dict(
                status="optimal",
                tests=[price(s, t) for t in tones],
                cost_us=lower,
                lower_us=lower,
                bound=proof,
                steps=history,
            )
        if status == "open":
            return dict(status="open", lower_us=lower, bound=proof, steps=history)
        forced = bounds_menu(s, link.response(point), data["source_hz"], False, report["control"])
        require(not any(has(forced, t) for t in tones), "invalid obstruction to proposed set")
        history[-1]["cut"] = len(cuts)
        cuts.append(point_as_record(data["reference"], link, point, forced))
    raise ValueError("unexpected proof state")


def select_experiment(data, report, states, s, seen):
    """Separate two actual explanations and, when possible, test one of them."""
    cuts = report["cuts"]
    lookup = {st.link.name: st.link for st in states}

    def realization(i):
        row = cuts[i]
        if row["site"] == "reference":
            return states[0].link.response(None)
        return lookup[row["site"]].response(tuple(map(F, row["values"])))

    extras = []
    for i, j in itertools.combinations(range(len(cuts)), 2):
        first, second = cuts[i]["forced"], cuts[j]["forced"]
        if choose(s, meet(first, second), seen) is None:
            extras.append(
                (int(bool(choose(s, first, seen))) + int(bool(choose(s, second, seen))), i, j)
            )
    for _, i, j in sorted(extras, key=lambda v: (-v[0], v[1], v[2]))[:4]:
        report["pair"] = [i, j]
        if data["source_hz"]:
            break
        a, b = realization(i), realization(j)
        sep = distinguish(s, report["control"], a, b, seen)
        report["separation"] = sep
        if sep.get("tone"):
            choices = []
            for k in (i, j):
                t = choose(s, meet(sep["spans"], cuts[k]["forced"]), seen)
                if t:
                    choices.append((s.key(t), k, t))
            if choices:
                _, k, t = min(choices)
                report.update(action=price(s, t), target=k, role="discriminate_and_test")
            else:
                report.update(action=sep["tone"], role="discriminate")
            return
    # For weak data, offer the cheapest witness for one surviving
    # hypothesis. It carries no promise about a different board.
    targets = [
        (s.key(t), i, t)
        for i, row in enumerate(cuts)
        if (t := choose(s, row["forced"], seen)) is not None
    ]
    if targets:
        _, i, t = min(targets)
        report.update(action=price(s, t), target=i, role="example_only")


def rescue(fixed, states, s, seen, cuts, drift):
    """Try to get a certified upper bound when the cost frontier is unresolved.

    Move each limiting probe toward the center of its supported region.
    A heuristic repair is never accepted without a new universal test.
    """
    original = [Tone(**t) for t in fixed["bound"]["tests"]]
    if not original or len(original) > 6:
        return
    centers = []
    for t in original:
        lo, hi = s.band(t.hz).lo, s.band(t.hz).hi
        for row in cuts:
            covered = next(((a, b) for a, b in row["forced"][t.recipe] if a <= t.hz <= b), None)
            if covered:
                lo = max(lo, covered[0])
                hi = min(hi, covered[1])
        mid = (lo + hi) // 2
        times = sorted(
            {lo, mid, hi, t.hz, (mid + lo) // 2, (mid + hi) // 2}, key=lambda h: (abs(h - mid), -h)
        )
        centers.append(next(Tone(h, t.recipe) for h in times if Tone(h, t.recipe) not in seen))
    for candidates in [centers, original + centers]:
        group = sorted(set(candidates), key=s.key)
        if len(group) > 10 or check_for_all(states, s, group, drift)[0] != "empty":
            continue
        for t in list(reversed(group)):
            shorter = [x for x in group if x != t]
            if not shorter:
                break
            if not all(any(has(row["forced"], x) for x in shorter) for row in cuts):
                continue
            if check_for_all(states, s, shorter, drift)[0] == "empty":
                group = shorter
        cost = sum(map(s.cost, group))
        require(cost >= fixed["lower_us"], "upper below verified lower bound")
        fixed.update(
            status="optimal" if cost == fixed["lower_us"] else "bounded",
            tests=[price(s, t) for t in group],
            cost_us=cost,
        )
        return


def plan(data, *, limit=18, rounds=24):
    require(type(rounds) is int and 0 <= rounds <= 96, "invalid certificate iteration limit")
    report = analyze(data, limit)
    report["round_limit"] = rounds
    report["role"] = "none"
    if report["status"] == "observed_failure":
        report["role"] = "retest"
    if not report.get("cuts"):
        return report
    report["initial_cuts"] = len(report["cuts"])
    if report["status"] == "guaranteed":
        report["one_probe"] = report["action"]
    s, ref, installed, measurements, ranges = context(data)
    seen = {row[0] for row in measurements}
    # Do not run disclosure or pricing again when a one-command proof
    # already attains even the finite-suite price bound.
    bound = prove_price(data, s, report["cuts"], seen)
    if report["status"] == "guaranteed" and bound.get("minimum_us") == report["action"]["cost_us"]:
        report.update(
            fixed=dict(
                status="optimal",
                tests=[report["action"]],
                cost_us=bound["minimum_us"],
                lower_us=bound["minimum_us"],
                bound=bound,
                steps=[],
            ),
            role="guaranteed",
        )
        return report
    states, _, _ = infer(s, ref, measurements, ranges, data["mode"])
    fixed = trial_set(data, report, states, s, seen, rounds)
    report["fixed"] = fixed
    if fixed["status"] == "open" and report["status"] != "guaranteed":
        rescue(fixed, states, s, seen, report["cuts"], data["source_hz"])
    if fixed["status"] in ("optimal", "bounded"):
        report["role"] = "guaranteed" if len(fixed["tests"]) == 1 else "sequence"
        report["action"] = fixed["tests"][0]
    elif report["status"] == "guaranteed":
        # A verified one-shot answer can still have an open gap against
        # cheaper combinations. Retain the upper bound and say so.
        require(fixed["status"] == "open", "valid command with impossible extension")
        upper = report["action"]["cost_us"]
        require(fixed["lower_us"] <= upper, "bad lower bound")
        fixed.update(
            status="optimal" if upper == fixed["lower_us"] else "bounded",
            tests=[report["action"]],
            cost_us=upper,
        )
        report["role"] = "guaranteed"
    else:
        report["action"] = None
        report.pop("separation", None)
        report.pop("pair", None)
        report.pop("target", None)
        select_experiment(data, report, states, s, seen)
    return report


def verify(data, report):
    """Verify a certificate directly. Do not run the search or trust its proposed values."""
    from nullbench.forest import Response
    from tools.next_probe import context, envelope

    require(
        report.get("input_id") == digest(data)
        and report.get("format") == "nullbench-inverse-report/1",
        "input changed",
    )
    s, ref, installed, measurements, ranges = context(data)
    require(
        report.get("grades") == [v[-1] for v in measurements]
        and report.get("readings") == len(measurements)
        and report.get("installed") == len(installed)
        and report.get("source_hz") == data["source_hz"],
        "grade changed",
    )
    if not report.get("cuts"):
        expected = analyze(data, report["search_limit"])
        expected.update(
            round_limit=report["round_limit"],
            role="retest" if expected["status"] == "observed_failure" else "none",
        )
        require(digest(expected) == digest(report), "different terminal decision")
        return
    require(
        all(v[-1] == "pass" for v in measurements[: len(installed)])
        and not any(v[-1] == "fail" for v in measurements),
        "ineligible evidence",
    )
    states, discarded, baseline = infer(s, ref, measurements, ranges, data["mode"])
    require(
        digest(report["remaining"]) == digest([envelope(q.link, q.box) for q in states])
        and report["excluded"] == discarded
        and report["nominal_compatible"] == baseline,
        "different inverse enclosure",
    )
    lookup = {st.link.name: st for st in states}
    seen = {row[0] for row in measurements}
    safe = bounds_menu(s, Response.from_net(ref), data["source_hz"], True)
    require(digest(safe) == digest(report["control"]), "control changed")
    menu = safe
    cuts = report["cuts"]
    require(
        type(report["initial_cuts"]) is int and 1 <= report["initial_cuts"] <= len(cuts) <= 256,
        "invalid cut inventory",
    )
    for i, cut in enumerate(cuts):
        if cut["site"] == "reference":
            require(baseline, "control excluded by record")
            link = states[0].link
            p = None
        else:
            st = lookup[cut["site"]]
            link = st.link
            p = tuple(map(F, cut["values"]))
            require(
                len(p) == 3
                and all(lo <= x <= hi for x, (lo, hi) in zip(p, st.domain.bounds()))
                and compatible(p, st.tests),
                "invalid compatible circuit",
            )
        forced = bounds_menu(s, link.response(p), data["source_hz"], False, safe)
        require(
            digest(cut) == digest(point_as_record(ref, link, p, forced)), "altered price witness"
        )
        if i < report["initial_cuts"]:
            menu = meet(menu, forced)
    t = choose(s, menu, seen)
    price_floor = s.cost(t) if t else None
    require(report["lower_us"] == price_floor, "single price changed")
    fixed = report["fixed"]
    rows = menu_rows(cuts, seen)
    if fixed["status"] == "impossible":
        require(not any(rows[str(fixed["obstruction"])].values()), "unsupported impossibility")
    else:
        require(fixed["status"] in ("bounded", "open", "optimal"), "unknown portfolio result")
        value = covering.verify(data["spec"], rows, rows, fixed["bound"])
        require(value == fixed["lower_us"], "price does not match cover")
    if fixed.get("tests"):
        require(not baseline and fixed["status"] != "impossible", "invalid guarantee")
        tones = [Tone(v["hz"], v["recipe"]) for v in fixed["tests"]]
        require(
            len(tones) == len(set(tones)) > 0
            and all(has(safe, t) and t not in seen for t in tones),
            "unsupported or repeated command",
        )
        require(
            [price(s, t) for t in tones] == fixed["tests"]
            and fixed["cost_us"] == sum(map(s.cost, tones))
            and fixed["lower_us"] <= fixed["cost_us"],
            "wrong command price",
        )
        require(
            fixed["status"] in ("bounded", "optimal")
            and (fixed["status"] == "optimal") == (fixed["lower_us"] == fixed["cost_us"]),
            "incomplete optimality",
        )
        require(
            check_for_all(states, s, tones, data["source_hz"])[0] == "empty",
            "one of the units can escape",
        )
        require(
            report["action"] == fixed["tests"][0]
            and report["role"] == ("sequence" if len(tones) > 1 else "guaranteed"),
            "wrong measurement",
        )
    else:
        require(fixed["status"] in ("open", "impossible"), "missing suite")
        computed = dict(cuts=cuts, control=safe, role="none", action=None)
        select_experiment(data, computed, states, s, seen)
        for field in ("pair", "action", "role", "separation", "target"):
            require(
                digest(computed.get(field)) == digest(report.get(field)),
                "inconsistent ambiguity follow-up",
            )
    if report["status"] == "no_single":
        require(t is None, "a single measurement was not ruled out")
    elif report["status"] == "guaranteed":
        first = report["one_probe"]
        x = Tone(first["hz"], first["recipe"])
        require(
            first == price(s, x)
            and x not in seen
            and has(safe, x)
            and t is not None
            and s.cost(x) - price_floor == report["gap_us"] >= 0
            and report.get("minimum") == (report["gap_us"] == 0)
            and not baseline
            and check_for_all(states, s, [x], data["source_hz"])[0] == "empty",
            "wrong single optimality",
        )
    else:
        require(report["status"] == "search_open", "different status")
