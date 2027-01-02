"""Resolve a motion ambiguity by requesting individual bytes of a later period.

For a single lane and setting, distinguish every compatible rising position,
even after the remaining errors. Read one byte at a time. Stop as soon as
the weaker question about change is settled.
"""

from __future__ import annotations

import itertools
from functools import lru_cache

from nullbench.model import digest, require
from tools import field_motion as m
from tools.field_source import sha


def byte(p, j):
    return (p >> (8 * (j % 6))) & 255


@lru_cache(maxsize=8192)
def options(known):
    bits = sum((v or 0) << (8 * j) for j, v in enumerate(known))
    mask = sum(255 << (8 * j) for j, v in enumerate(known) if v is not None)
    return tuple(
        (s, w, p, 1 - ((p ^ bits) & mask).bit_count())
        for s, w, p in m.TEMPLATES
        if ((p ^ bits) & mask).bit_count() <= 1
    )


def pair_constraints(pool):
    """Distance needed between predictions on new bytes, by pulse pair."""
    rows = {}
    for a, b in itertools.combinations(pool, 2):
        if a[0] == b[0]:
            continue
        weight = tuple(byte(a[2] ^ b[2], k).bit_count() for k in range(6))
        key = (weight, a[3] + b[3] + 1)
        rows.setdefault(key, (a, b))
    return rows


def violation(js, constraints, loss):
    for (weight, need), models in constraints.items():
        selected = [weight[k] for k in js]
        gap = sum(selected) - (max(selected, default=0) if loss else 0)
        if gap < need:
            return dict(
                rises=[v[0] for v in models],
                widths=[v[1] for v in models],
                remaining=[v[3] for v in models],
                separation=gap,
                required=need,
            )


def positions(js):
    used = [0] * 6
    result = []
    for j in js:
        used[j] += 1
        result.append(6 * used[j] + j)
    return sorted(result)


@lru_cache(maxsize=4096)
def _compile(known):
    pool = options(known)
    require(bool(pool) and known.count(None) <= 1, "no compatible pulse")
    constraints = pair_constraints(pool)
    loss = None not in known
    counts = []
    for price in range(7):
        rejected = []
        for js in itertools.combinations_with_replacement(range(6), price):
            fault = violation(js, constraints, loss)
            if not fault:
                return dict(
                    cost=price,
                    offsets=positions(js),
                    cheaper=counts,
                    hypotheses=len(pool),
                    rises=sorted({v[0] for v in pool}),
                    loss_left=int(loss),
                )
            rejected.append((js, fault))
        counts.append(
            dict(
                cost=price,
                excluded=len(rejected),
                digest=digest(rejected),
                example=dict(offsets=positions(rejected[0][0]), **rejected[0][1]),
            )
        )
    return None


def compile_queries(known):
    """Exact minimum multiset up to six further byte reads. None is unresolved."""
    import copy

    require(m.explain(list(known))[0] == "active", "not an identified pulsed return")
    return copy.deepcopy(_compile(tuple(known)))


def update(pool, j, v):
    if v is None:
        return pool
    require(type(v) is int and 0 <= v <= 255, "expected a byte or null")
    out = []
    for s, w, p, e in pool:
        remaining = e - (byte(p, j) ^ v).bit_count()
        if remaining >= 0:
            out.append((s, w, p, remaining))
    return tuple(out)


def follow(data, report, readings=()):
    """Ask only for specified additional positions and reject unrequested data."""
    require(
        type(readings) in (list, tuple) and len(readings) <= 24, "expected a short follow-up list"
    )
    target = tuple(report["pair"])
    final = report["steps"][-1]
    result = dict(status="hold", queries=[], plans=[], decision=final)
    if (
        len(data) != 12
        or report["action"] != "hold"
        or not final["shifts"]
        or final["unsupported"]
        or final["unresolved_controls"]
    ):
        require(not readings, "follow-up not applicable")
        return None
    known = {(k, i): tuple(data[i, j][k - 8] for j in range(6)) for k in m.LANES for i in (0, 1)}
    rows = {k: m.changes(list(known[k, 0]), list(known[k, 1])) for k in m.LANES}
    pending = [r["lane"] for r in final["result"] if r["status"] == "unresolved" and "minimum" in r]
    pools = {(k, i): options(known[k, i]) for k in pending for i in (0, 1)}
    cursor = 0
    for k in pending:
        plans = [(compile_queries(known[k, i]), i) for i in (0, 1)]
        for plan, i in sorted(plans, key=lambda p: p[0]["cost"] if p[0] else 99):
            if not plan or not plan["cost"]:
                continue
            result["plans"].append(dict(lane=k, setting=i, proof=plan))
            missing = known[k, i].count(None)
            for j in plan["offsets"]:
                request = dict(lane=k, setting=i, offset=j)
                if cursor == len(readings):
                    return dict(result, status="request", next=request)
                answer = readings[cursor]
                require(
                    type(answer) is dict
                    and set(answer) == {"lane", "offset", "setting", "value"}
                    and all(type(answer[p]) is int and answer[p] == v for p, v in request.items()),
                    "unexpected follow-up",
                )
                v = answer["value"]
                missing += v is None
                require(missing <= 1, "loss allowance exceeded")
                cursor += 1
                result["queries"].append(dict(**request, erased=v is None))
                pools[k, i] = update(pools[k, i], j, v)
                if not pools[k, i]:
                    require(cursor == len(readings), "extra data after model failure")
                    result["status"] = "model-conflict"
                    return result
                delta = sorted({m.wrap(b[0] - a[0]) for a in pools[k, 0] for b in pools[k, 1]})
                rows[k] = ("active", delta)
                result["decision"] = decision = m.decision(rows, target)
                if decision["settled"]:
                    require(cursor == len(readings), "unrequested observations")
                    result["status"] = "resolved"
                    return result
                if len({a[0] for a in pools[k, i]}) == 1:
                    break
            if (
                next(r for r in result["decision"]["result"] if r["lane"] == k)["status"]
                != "unresolved"
            ):
                break
    require(cursor == len(readings), "unused follow-up")
    return result


def evaluate(raw, lane, readings=()):
    data = m.parse(raw)
    report = m.analyze(data, lane)
    more = follow(data, report, readings)
    return dict(
        **report,
        source=sha(raw),
        follow=more,
        trace=digest(readings),
        competing=m.witness(data, report),
    )
