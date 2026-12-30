"""Find the fewest recorded error bounds that could make one probe decisive.

This is a conditional study of calibration, never a change to recorded data.
A row qualifies only if its original center can be independently justified
at the proposed radius. A fresh observation with a different center is a
different problem and must be analyzed from scratch.
"""

from __future__ import annotations

import argparse
import itertools
import math
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path

from nullbench.forest import Response
from nullbench.model import Tone, canonical, digest, number, read, require
from nullbench.storage import put_once
from tools.fixed_trace import check_for_all
from tools.inverse import compatible, frac, links
from tools.next_probe import analyze, bounds_menu, choose, context, has, infer, meet
from tools.trace_cases import demo
from tools.trace_io import json_bytes, load

FORMAT = "nullbench-calibration-study/1"


def resize(data, radius, subset):
    alternative = deepcopy(data)
    require(list(subset) == sorted(set(subset)), "invalid calibration indices")
    for i in subset:
        require(
            type(i) is int
            and 0 <= i < len(data["readings"])
            and data["readings"][i]["radius"] > radius,
            "only tighten an existing radius",
        )
        alternative["readings"][i]["radius"] = radius
    return alternative


def options(data, radius):
    s, ref, installed, rows, domain = context(data)
    target = frac(number(radius, 1e-12, 0.2))
    require(
        all(g == "pass" for *_, g in rows[: len(installed)])
        and not any(g == "fail" for *_, g in rows),
        "resolve the existing grades first",
    )
    # Never substitute a tighter radius to manufacture a failure on an existing row.
    from tools.next_probe import grade

    for t, x, y, err, _ in rows[len(installed) :]:
        require(
            grade(s.band(t.hz), x, y, max(min(target, err), frac(s.recipe(t.recipe).guard)))
            != "fail",
            "target would change an existing outcome to failure. Recalibrate that row first",
        )
    return s, ref, rows, domain, tuple(i for i, r in enumerate(rows) if r[3] > target)


def witness(link, values, rows, domain, radius):
    """Which optional improvements would rule out this actual circuit?"""
    if values is None:
        name = "reference"
    else:
        name = link.name
        require(
            len(values) == 3
            and all(a <= p <= b for p, (a, b) in zip(values, link.region(domain).bounds())),
            "example outside physical range",
        )
    removed = []
    for i, (t, x, y, err, _) in enumerate(rows):
        u, v = link.at(values, t.hz)
        r2 = (u - x) ** 2 + (v - y) ** 2
        require(r2 <= err**2, "base witness disagrees with original measurement")
        if r2 > frac(radius) ** 2:
            removed.append(i)
    return dict(
        site=name,
        values=[str(v) for v in values] if values is not None else [],
        removable_by=removed,
    )


def subset_solver(rows, blocks, budget):
    """Minimum hitting set, subject to monotone sets already shown inconsistent."""
    forbidden = [frozenset(v) for v in blocks]
    cache = {}

    def visit(chosen):
        if chosen in cache:
            return cache[chosen]
        budget[0] -= 1
        if budget[0] < 0:
            raise OverflowError("calibration search budget reached")
        result = None
        if not any(b <= chosen for b in forbidden):
            need = next((q for q in rows if q.isdisjoint(chosen)), None)
            if need is None:
                result = tuple(sorted(chosen))
            elif need:
                best = (math.inf, ())
                for i in sorted(need):
                    option = visit(chosen | {i})
                    if option is not None and (len(option), option) < best:
                        best = (len(option), option)
                        result = option
        cache[chosen] = result
        return result

    return visit(frozenset())


def lower(s, safe, seen, points, blocked):
    """Partition candidate commands by which feasible circuits can escape.

    Inside each interval a cheaper frequency is always at the high end.
    Every escaping circuit needs at least one tighter conflicting row.
    """
    best = None
    solved = {}
    budget = [100000]
    for recipe, windows in safe.items():
        fences = {z for item in points for a, b in item["forced"][recipe] for z in (a, b + 1)}
        for lo, hi in windows:
            parts = sorted({lo, hi + 1, *[x for x in fences if lo < x <= hi]})
            for left, after in zip(parts, parts[1:]):
                h = after - 1
                while left <= h and Tone(h, recipe) in seen:
                    h -= 1
                if h < left:
                    continue
                tone = Tone(h, recipe)
                rows = {tuple(p["removable_by"]) for p in points if not has(p["forced"], tone)}
                if () in rows:
                    continue
                labels = []
                for row in sorted(rows, key=lambda x: (len(x), x)):
                    fr = frozenset(row)
                    if not any(label <= fr for label in labels):
                        labels.append(fr)
                key = tuple(labels)
                if key not in solved:
                    solved[key] = subset_solver(key, blocked, budget)
                pick = solved[key]
                if pick is None:
                    continue
                this = (len(pick), *s.key(tone), pick)
                if best is None or this < best:
                    best = this
    if best is None:
        return None
    k, price, neg_h, recipe, pick = best
    return dict(count=k, cost_us=price, indices=list(pick), tone=Tone(-neg_h, recipe).to_dict())


def optimize(data, radius, *, limit=32):
    s, ref, rows, domain, allowed = options(data, radius)
    require(type(limit) is int and 1 <= limit <= 96, "invalid calibration budget")
    lookup = {link.name: link for link in links(ref, data["mode"])}
    nominal = next(iter(lookup.values()))
    points = {}
    used = {t for t, *_ in rows}
    safe = bounds_menu(s, Response.from_net(ref), data["source_hz"], True)
    answer = dict(
        format=FORMAT,
        input_id=digest(data),
        target=radius,
        eligible=list(allowed),
        limit=limit,
        status="open",
        steps=[],
        blocked=[],
        witnesses=[],
        best=None,
        lower=None,
    )

    def insert(name, values, forced):
        k = (name, *values)
        if k in points:
            return
        link = lookup[name] if name != "reference" else nominal
        q = witness(link, tuple(map(F, values)) if values else None, rows, domain, radius)
        q["forced"] = forced
        points[k] = q
        answer["witnesses"].append(q)

    for _ in range(limit):
        try:
            opt = lower(s, safe, used, points.values(), answer["blocked"])
        except OverflowError:
            answer["lower"] = None
            break
        answer["lower"] = opt
        if opt is None:
            answer["status"] = "impossible"
            break
        choice = opt["indices"]
        alt = resize(data, radius, choice)
        report = analyze(alt, 18)
        before = len(points)
        if report["status"] == "inconsistent":
            answer["blocked"].append(choice)
        if report.get("nominal_compatible"):
            insert("reference", [], {r.name: [] for r in s.recipes})
        for cut in report.get("cuts", []):
            insert(cut["site"], cut["values"], cut["forced"])
        answer["steps"].append(
            dict(
                indices=choice,
                status=report["status"],
                added=len(points) - before,
                lower=opt,
                decision=digest(report),
            )
        )
        if report["status"] == "guaranteed":
            t = report["action"]
            incumbent = dict(
                count=len(choice),
                indices=choice,
                cost_us=t["cost_us"],
                tone=dict(hz=t["hz"], recipe=t["recipe"]),
            )
            prev = answer["best"]
            if prev is None or (len(choice), t["cost_us"]) < (prev["count"], prev["cost_us"]):
                answer["best"] = incumbent
        if report["status"] != "inconsistent" and len(points) == before:
            break
    try:
        bound = lower(s, safe, used, points.values(), answer["blocked"])
    except OverflowError:
        answer.update(status="open", lower=None)
        return answer
    answer["lower"] = bound
    best = answer["best"]
    if bound is None:
        require(best is None, "feasible result removed")
        answer["status"] = "impossible"
    elif best:
        require(
            (best["count"], best["cost_us"]) >= (bound["count"], bound["cost_us"]), "invalid floor"
        )
        answer["status"] = (
            "optimal"
            if (best["count"], best["cost_us"]) == (bound["count"], bound["cost_us"])
            else "bounded"
        )
    return answer


def independent_bound(s, used, safe, points, eligible, blocked, up_to, cap=120000):
    """A second proof for small problems by exhaustive enumeration of row subsets."""
    if sum(math.comb(len(eligible), k) for k in range(up_to + 1)) > cap:
        return None, False
    for k in range(up_to + 1):
        best = None
        for subset in itertools.combinations(eligible, k):
            chosen = set(subset)
            if any(chosen.issuperset(b) for b in blocked):
                continue
            menu = safe
            for point in points:
                if chosen.isdisjoint(point["removable_by"]):
                    menu = meet(menu, point["forced"])
                    if not any(menu.values()):
                        break
            t = choose(s, menu, used)
            if t:
                option = (k, *s.key(t), subset)
                if best is None or option < best:
                    best = option
        if best:
            return best, True
    return None, True


def verify(data, answer):
    require(
        answer["format"] == FORMAT and answer["input_id"] == digest(data),
        "wrong calibration report",
    )
    radius = answer["target"]
    s, ref, rows, domain, allowed = options(data, radius)
    require(answer["eligible"] == list(allowed), "changed eligible rows")
    lookup = {x.name: x for x in links(ref, data["mode"])}
    used = {t for t, *_ in rows}
    safe = bounds_menu(s, Response.from_net(ref), data["source_hz"], True)
    for point in answer["witnesses"]:
        reference = point["site"] == "reference"
        link = next(iter(lookup.values())) if reference else lookup[point["site"]]
        v = None if reference else tuple(map(F, point["values"]))
        row = witness(link, v, rows, domain, radius)
        row["forced"] = bounds_menu(s, link.response(v), data["source_hz"], False, safe)
        require(digest(row) == digest(point), "altered calibration witness or command cells")
    for forbidden in answer["blocked"]:
        sub = resize(data, radius, forbidden)
        rr = context(sub)[3]
        states, _, nominal = infer(s, ref, rr, domain, data["mode"])
        require(not states and not nominal, "unsupported calibration exclusion")
    try:
        floor = lower(s, safe, used, answer["witnesses"], answer["blocked"])
    except OverflowError:
        require(answer["status"] == "open" and answer["lower"] is None, "unverified floor")
        floor = None
        incomplete = True
    else:
        incomplete = False
    require(answer["lower"] == floor, "wrong calibration floor")
    comparison = None
    if not incomplete:
        bound, checked = independent_bound(
            s,
            used,
            safe,
            answer["witnesses"],
            allowed,
            answer["blocked"],
            floor["count"] if floor else len(allowed),
        )
        if checked:
            expected = (
                None
                if floor is None
                else (
                    floor["count"],
                    floor["cost_us"],
                    -floor["tone"]["hz"],
                    floor["tone"]["recipe"],
                    tuple(floor["indices"]),
                )
            )
            require(bound == expected, "exhaustive check disagrees")
            comparison = True
    best = answer["best"]
    status = "open" if floor or incomplete else "impossible"
    if best:
        chosen = best["indices"]
        require(
            len(chosen) == best["count"] and set(chosen) <= set(allowed),
            "changed calibration selection",
        )
        other = context(resize(data, radius, chosen))[3]
        states, _, nominal = infer(s, ref, other, domain, data["mode"])
        require(
            not nominal
            and any(c.example is not None and compatible(c.example, c.tests) for c in states),
            "no supported unit remains",
        )
        t = Tone(**best["tone"])
        require(
            t not in used
            and has(safe, t)
            and best["cost_us"] == s.cost(t)
            and check_for_all(states, s, [t], data["source_hz"])[0] == "empty",
            "the proposed calibration does not justify this test",
        )
        if not incomplete:
            require(
                floor and (floor["count"], floor["cost_us"]) <= (best["count"], best["cost_us"]),
                "lower bound not valid",
            )
            status = (
                "optimal"
                if (best["count"], best["cost_us"]) == (floor["count"], floor["cost_us"])
                else "bounded"
            )
    require(answer["status"] == status, "incorrect calibration claim")
    return dict(exhaustive=comparison, witnesses=len(answer["witnesses"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "input",
        nargs="?",
        type=Path,
        help="case directory or trace.json. Defaults to the Ridge demonstration",
    )
    p.add_argument("--radius", type=float, default=0.00025)
    p.add_argument("--limit", type=int, default=32)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--out", type=Path, help="save a write-once calibration report")
    g.add_argument("--check", type=Path, help="recheck an existing calibration report")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    try:
        data = load(args.input) if args.input else demo()
        report = read(args.check) if args.check else optimize(data, args.radius, limit=args.limit)
        audit = verify(data, report)
        if args.check:
            require(
                digest(optimize(data, report["target"], limit=report["limit"])) == digest(report),
                "calibration search did not reproduce",
            )
        if args.out:
            put_once(args.out, json_bytes(report))
        if args.json:
            print(canonical(report))
            return
        best = report["best"]
        print("Conditional calibration study ·", report["status"])
        if best:
            indices = best["indices"]
            print(
                "Rows to validate",
                [(k + 1, data["readings"][k]["hz"]) for k in indices],
                "at radius",
                report["target"],
            )
            print(
                "Then test",
                best["tone"]["hz"],
                "Hz",
                best["tone"]["recipe"],
                "at",
                best["cost_us"] / 1000,
                "ms",
            )
        print("Original observations unchanged. A new center requires a fresh analysis.")
        print(canonical(audit))
    except (ValueError, ArithmeticError, OSError, KeyError, TypeError, IndexError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
