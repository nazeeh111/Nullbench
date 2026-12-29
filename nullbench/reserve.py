"""Least-cost tests that must withstand both read error and source detuning.

The menu solver supplies a lower bound. Every recommended probe then needs a
continuous polynomial certificate over its entire two-hertz uncertainty window.
"""

from __future__ import annotations

from fractions import Fraction as F

from .forest import Response, _basis, poly
from .journal import initial
from .model import Tone, digest, load_case, require
from .search import analyze, cover, points, replay

RADIUS = 1


def positive(polynomial, a, b, strict):
    """Sufficient sign proof on [a,b], including weak endpoint inequalities."""
    degree = len(polynomial) - 1
    for i, row in enumerate(_basis(degree, a, b)):
        value = sum(x * y for x, y in zip(row, polynomial))
        if value < 0 or (strict and not value and i in (0, degree)):
            return False
    return True


def certify(conditions, lo, hi, depth=0):
    """Each condition is a polynomial that must be positive or nonnegative.

    Never turn a failed proof attempt into a negative result. A negative
    result includes an actual violating frequency. Arithmetic is rational.
    """
    a, b = lo**2, hi**2
    checks = 0
    for p, strict in conditions:
        if positive(p, a, b, strict):
            continue
        for x in (lo, hi, (F(lo) + hi) / 2):
            v = poly(p, x * x)
            if v < 0 or strict and not v:
                return 0, str(x)
        require(depth < 32, "source window sign unresolved")
        mid = (F(lo) + hi) / 2
        for left, right in ((lo, mid), (mid, hi)):
            count, bad = certify(conditions, left, right, depth + 1)
            if bad is not None:
                return 0, bad
            checks += count
        return checks, None
    return 1, None


def window(spec, t, response, goal, *, original=False):
    require(goal in ("pass", "fail"), "invalid window objective")
    b = spec.band(t.hz)
    start = t.hz - RADIUS
    end = t.hz + RADIUS
    if not original and (start < b.lo or end > b.hi):
        return dict(certified=False, reason="window crosses band edge")
    low, high = F(str(b.minimum)), F(str(b.maximum))
    u = 2 * F(str(spec.recipe(t.recipe).guard))
    conditions = [(response.q, True)]

    def below(limit):
        return tuple(-x for x in response.above(limit))

    if goal == "pass":
        side = "pass"
        if u > high:
            return dict(certified=False, reason="guard wider than upper limit")
        if low > 0:
            conditions.append((response.above(low + u), False))
        conditions.append((below(high - u), False))
    elif low > u and poly(response.above(low - u), t.hz**2) < 0:
        side = "low"
        conditions.append((below(low - u), True))
    elif poly(response.above(high + u), t.hz**2) > 0:
        side = "high"
        conditions.append((response.above(high + u), True))
    else:
        return dict(certified=False, reason="reading can reach the limit", frequency=str(t.hz))

    leaves, bad = certify(conditions, start, end)
    if bad is not None:
        return dict(certified=False, reason="source window disproved", frequency=bad)
    return dict(certified=True, direction=side, leaves=leaves)


def necessary(spec, response, desired):
    intervals = {}
    for r in spec.recipes:
        runs = []
        for band in spec.bands:
            pieces, _ = response.partition(band, 2 * F(str(r.guard)))
            for a, b, label in pieces:
                if label == desired and b - a >= 2 * RADIUS:
                    runs.append([a + RADIUS, b - RADIUS, label])
        intervals[r.name] = runs
    return {"ranges": intervals}


def eliminate(atlas, t):
    runs = atlas["ranges"][t.recipe]
    revised = []
    for a, b, label in runs:
        if a <= t.hz <= b:
            if a < t.hz:
                revised.append([a, t.hz - 1, label])
            if t.hz < b:
                revised.append([t.hz + 1, b, label])
        else:
            revised.append([a, b, label])
    require(revised != runs, "an excluded setting reappeared")
    atlas["ranges"][t.recipe] = revised


def reserve(data, nominal=None, *, prior=None):
    s, ref, nets = load_case(data)
    report = nominal if nominal is not None else analyze(data)
    require(report["input_id"] == digest(data), "wrong nominal input")
    keys = sorted(k for k, r in report["builds"].items() if r["status"] == "counterexample")
    require(set(report["builds"]) == set(nets), "nominal builds missing")
    responses = {"reference": Response.from_net(ref)}
    responses.update({k: Response.from_net(nets[k]) for k in keys})
    cache = {}

    def test(key, t, old=False):
        identity = (key, t, old)
        if identity not in cache:
            cache[identity] = window(
                s, t, responses[key], "pass" if old or key == "reference" else "fail", original=old
            )
        return cache[identity]

    def original(k):
        return [
            {**t.to_dict(), **test(k, t, True)}
            for t in s.legacy
            if not test(k, t, True)["certified"]
        ]

    control = original("reference")
    previous = []
    history = {}
    if prior is not None:
        require(replay(data, prior, ref)["verdict"] == "pass", "existing suite rejects reference")
        previous = prior["added"]
        old_tones = [Tone(**t) for t in previous]
        catches = {}
        for k in keys:
            for t in old_tones:
                if all(test(key, t)["certified"] for key in ("reference", k)):
                    catches[k] = t.to_dict()
                    break
        keys = [k for k in keys if k not in catches]
        history = {
            "prior_id": digest(prior),
            "preserved": len(previous),
            "already_covered": catches,
            "reference_prior_not_guaranteed": [
                t.to_dict() for t in old_tones if not test("reference", t, True)["certified"]
            ],
        }
    table = {
        k: necessary(s, response, "pass" if k == "reference" else "fail")
        for k, response in responses.items()
        if k == "reference" or k in keys
    }
    rejected = []
    while True:
        choices = points(s, [table[k] for k in keys], table["reference"])
        cost, chosen, states = cover(s, choices)
        minimum = {}
        hits = {}
        for mask, t in sorted(choices.items(), key=lambda entry: s.key(entry[1])):
            hits[t] = [key for i, key in enumerate(keys) if mask >> i & 1]
            for key in hits[t]:
                minimum.setdefault(key, t)
        cuts = []
        for t in sorted(set(minimum.values()) | set(chosen)):
            relevant = hits[t] if t in chosen else [k for k in hits[t] if minimum.get(k) == t]
            for k in ["reference", *relevant]:
                proof = test(k, t)
                if not proof["certified"]:
                    eliminate(table[k], t)
                    cuts.append({"build": k, "tone": t.to_dict(), "proof": proof})
        if not cuts:
            break
        rejected += cuts
        require(len(rejected) <= 50000, "too many source-window refinements")

    rows = {}
    for k in keys:
        w = report["builds"][k]["witness"]
        nominal_t = Tone(w["hz"], w["recipe"])
        original_misses = original(k)
        row = {
            "original_not_guaranteed": original_misses,
            "nominal_witness_robust": all(
                test(j, nominal_t)["certified"] for j in ("reference", k)
            ),
            "nominal_suite_catches": any(
                all(test(j, Tone(**t))["certified"] for j in ("reference", k))
                for t in report["suite"]["added"]
            ),
            "status": "no_robust_setting",
        }
        if k in minimum:
            t = minimum[k]
            require(s.cost(t) >= w["cost_us"], "reserve optimum better than nominal")
            catches = [u for u in chosen if k in hits[u]]
            require(catches, "uncovered robust failure")
            row.update(
                status="conditional" if control or original_misses else "guaranteed",
                witness={
                    **s.describe(t),
                    "premium_us": s.cost(t) - w["cost_us"],
                    "proof": test(k, t),
                    "control": test("reference", t),
                },
                caught_by=[{**u.to_dict(), "proof": test(k, u)} for u in catches],
            )
        rows[k] = row

    suite = {**initial(data), "added": [*previous, *(t.to_dict() for t in chosen)]}
    require(replay(data, suite, ref)["verdict"] == "pass", "nominal reference regression")
    for k in minimum:
        require(replay(data, suite, nets[k])["verdict"] == "fail", "nominal rejection failed")
    return {
        **history,
        "format": "nullbench-reserve/1",
        "input_id": digest(data),
        "nominal_report": digest(report),
        "frequency_error_hz": RADIUS,
        "measurement_error_in_guards": 1,
        "reference_original_not_guaranteed": control,
        "builds": rows,
        "suite": suite,
        "suite_us": cost,
        "search_states": states,
        "refinements": rejected,
        "shared": [
            {**s.describe(t), "control": test("reference", t), "covers": hits[t]} for t in chosen
        ],
    }
