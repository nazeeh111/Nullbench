"""Price a shared extension and issue a checkable lower bound on its cost.

All obligations are bit positions. Hard obligations suffice for a lower
bound. A proposed optimum still has to cover every original failure.
"""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from nullbench.model import require
from nullbench.search import points
from tools.audit import price


def bits(mask):
    while mask:
        bit = mask & -mask
        yield bit
        mask ^= bit


def segments(s, rows, names):
    reference = {"ranges": {r.name: [[b.lo, b.hi, "pass"] for b in s.bands] for r in s.recipes}}
    alternatives = points(s, [dict(ranges=rows[k]) for k in names], reference)
    candidates = [(s.cost(t), m, t) for m, t in alternatives.items()]
    return sorted(
        candidates, key=lambda item: (item[0], -item[1].bit_count(), -item[2].hz, item[2].recipe)
    )


def hardest(n, commands):
    support = [0] * n
    for j, (_, mask, _) in enumerate(commands):
        for bit in bits(mask):
            support[bit.bit_length() - 1] |= 1 << j
    require(all(support), "infeasible target")
    # The support of an easier point contains that of a harder one. Any
    # solution for the latter is necessarily a solution for the former.
    selected = []
    for i, choices in sorted(enumerate(support), key=lambda x: (x[1].bit_count(), x[0])):
        if any(support[k] & choices == support[k] for k in selected):
            continue
        selected.append(i)
    return sorted(selected)


def pareto(candidates):
    out = []
    for c, m, t in candidates:
        if not m or any(m & p == m for _, p, _ in out):
            continue
        out.append((c, m, t))
    return out


def components(commands):
    clusters = []
    for _, mask, _ in commands:
        separate = []
        for group in clusters:
            if mask & group:
                mask |= group
            else:
                separate.append(group)
        clusters = [*separate, mask]
    return sorted(clusters)


def optimize(s, rows, targets, limit=250000):
    names = sorted(targets)
    require(len(set(names)) == len(names), "duplicate design target")
    if not names:
        return dict(tests=[], basis=[], commands=[], bounds=[], minimum_us=0, targets=0, segments=0)
    initial = segments(s, rows, names)
    indices = hardest(len(names), initial)
    basis = [names[i] for i in indices]
    # Retain all original targets for the final feasible price check.
    commands = pareto(segments(s, rows, basis))
    inc = defaultdict(list)
    for j, (_, m, _) in enumerate(commands):
        for bit in bits(m):
            inc[bit].append(j)
    traces = {}

    @lru_cache(None)
    def solve(todo):
        if not todo:
            return 0, ()
        require(solve.cache_info().misses <= limit, "shared price proof exceeded search budget")
        pivot = min(bits(todo), key=lambda b: len(inc[b]))
        best = None
        for i in inc[pivot]:
            charge, mask, _ = commands[i]
            price, tail = solve(todo & ~mask)
            trial = (price + charge, tuple(sorted((i, *tail))))
            if best is None or (trial[0], len(trial[1]), trial[1]) < (
                best[0],
                len(best[1]),
                best[1],
            ):
                best = trial
        require(best is not None, "missing branch")
        traces[todo] = [format(todo, "x"), pivot.bit_length() - 1, best[0]]
        return best

    opt = 0
    chosen = []
    for component in components(commands):
        charge, ids = solve(component)
        opt += charge
        chosen.extend(ids)
    selected = [commands[j][2] for j in sorted(chosen)]
    require(
        opt == sum(s.cost(t) for t in selected) and len(set(selected)) == len(selected),
        "invalid optimal bill",
    )
    for key in names:
        require(
            any(
                any(a <= t.hz <= b and v == "fail" for a, b, v in rows[key][t.recipe])
                for t in selected
            ),
            "reduced solution lost a target",
        )
    return dict(
        targets=len(names),
        basis=basis,
        minimum_us=opt,
        tests=[t.to_dict() for t in selected],
        commands=[dict(test=t.to_dict(), cost_us=c, mask=format(m, "x")) for c, m, t in commands],
        segments=len(initial),
        bounds=[traces[k] for k in sorted(traces)],
    )


def mask_at(rows, names, t):
    value = 0
    for j, name in enumerate(names):
        if any(a <= t["hz"] <= b and v == "fail" for a, b, v in rows[name][t["recipe"]]):
            value |= 1 << j
    return value


def verify(spec, rows, targets, proof, *, records=False):
    """Check feasibility on all cases, and the lower bound on a subset.

    Reconstruct the true price frontier by a different endpoint sweep. For
    each possible coverage pattern there must be a listed command of no
    greater price covering at least that subset of the hard obligations.
    """
    names = sorted(targets)
    basis = proof["basis"]
    require(
        proof["targets"] == len(names)
        and len(basis) == len(set(basis))
        and set(basis) <= set(names),
        "invalid lower-bound witnesses",
    )

    def rate(h, recipe):
        if records:
            return next(q["records"] for q in spec["recipes"] if q["name"] == recipe)
        return price(spec, h, recipe)

    def paid(t):
        h = t["hz"]
        require(
            type(h) is int
            and any(b["lo"] <= h <= b["hi"] for b in spec["bands"])
            and any(r["name"] == t["recipe"] for r in spec["recipes"]),
            "illegal test",
        )
        return rate(h, t["recipe"])

    hit = cost = 0
    for t in proof["tests"]:
        cost += paid(t)
        hit |= mask_at(rows, names, t)
    require(
        hit == (1 << len(names)) - 1 and cost == proof["minimum_us"],
        "incomplete or mispriced solution",
    )
    options = []
    for cmd in proof["commands"]:
        t = cmd["test"]
        m = mask_at(rows, basis, t)
        require(
            m == int(cmd["mask"], 16) > 0 and cmd["cost_us"] == paid(t), "fictitious coverage mask"
        )
        options.append((cmd["cost_us"], m))
    for rec in spec["recipes"]:
        recipe = rec["name"]
        for band in spec["bands"]:
            # Traverse from high price-efficiency to low, using interval starts
            # only for erasing and interval ends only for inserting bits.
            add = defaultdict(int)
            erase = defaultdict(int)
            for j, name in enumerate(basis):
                for lo, hi, status in rows[name][recipe]:
                    if status != "fail" or lo > band["hi"] or hi < band["lo"]:
                        continue
                    add[min(hi, band["hi"])] |= 1 << j
                    erase[max(lo, band["lo"]) - 1] |= 1 << j
            active = 0
            for h in sorted(add.keys() | erase.keys(), reverse=True):
                active = (active & ~erase[h]) | add[h]
                if not active:
                    continue
                charge = rate(h, recipe)
                require(
                    any(c <= charge and (m & active) == active for c, m in options),
                    "unaccounted cheaper setting",
                )
            require(active == 0, "unclosed coverage")

    # A lower bound for removing bit p holds if every purchase that removes p
    # costs at least the bound after adding the bound on the remaining task.
    proved = {0: 0}
    full = (1 << len(basis)) - 1
    for s, j, subtotal in proof["bounds"]:
        task = int(s, 16)
        pivot = 1 << j
        require(
            task & pivot and task & full == task and task not in proved, "bad certificate state"
        )
        possible = []
        for c, m in options:
            if not m & pivot:
                continue
            rest = task & ~m
            require(rest in proved, "missing subproblem proof")
            possible.append(c + proved[rest])
        require(possible and min(possible) == subtotal, "wrong lower bound")
        proved[task] = subtotal
    # Supports in different blocks are disjoint, so their bounds can be added.
    lower = 0
    while full:
        group = full & -full
        while True:
            new = group
            for _, m in options:
                if m & group:
                    new |= m
            if new == group:
                break
            group = new
        require(group & full == group and group in proved, "missing component proof")
        lower += proved[group]
        full ^= group
    require(lower == cost, "proven lower bound does not meet proposed price")
    return cost
