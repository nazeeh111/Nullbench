"""Fit one current mask to multiple past failures, optionally tolerating a lost reading.

This is a retrofit to known cases. The blinded replay uses field_prune instead.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_cell import records, screen
from tools.field_source import ROOT, Archive, publish
from tools.field_sparse import DENOM, PARTS, Contract, identify

IDLE_UA = 70000
PROFILES = ((False, 0), (False, 1), (True, 0), (True, 1))


@dataclass(frozen=True)
class Budget:
    unit: str
    sequence: int
    base: int
    release: tuple[int, ...]
    idle_ms: int

    def cost(self, mask, loss):
        """Twice the worst-case remaining area. Missing samples revert to the ceiling."""
        reductions = [self.release[j - 1] if j <= len(self.release) else 0 for j in mask]
        return self.base - sum(reductions) + (max(reductions, default=0) if loss else 0)

    def order(self):
        return sorted(range(1, len(self.release) + 1), key=lambda j: (-self.release[j - 1], j))

    def optimum(self, permitted, loss):
        """Best k retain the k largest savings, of which the largest may be lost."""
        require(loss in (0, 1), "unsupported loss budget")
        if self.base <= permitted:
            return 0
        area = self.base
        for k, j in enumerate(self.order(), 1):
            if k > loss:
                area -= self.release[j - 1]
            if area <= permitted:
                return k
        return None


def allowance(spec):
    return ((spec.limit - 1) * DENOM) // (PARTS + spec.clock_ppm)


def make_budget(trace, spec, unit, interlock):
    event, readings = identify(trace, screen(trace), spec)
    time = event.time
    delay = time[event.start - 1] if interlock else 0
    # Separate assumption. A fixture record must establish this entire idle interval.
    base = 2 * (time[-1] * spec.ceiling - delay * (spec.ceiling - IDLE_UA))
    extra = []
    for j in range(event.start, len(time)):
        released = event.weight(j) * max(0, spec.ceiling - (readings[j] + spec.current_ua))
        if j <= event.early:
            base -= released
        else:
            extra.append(released)
    return Budget(unit, trace.sequence, base, tuple(extra), delay)


def name(case):
    return [case.unit, case.sequence]


def joint_order(first, second, k):
    """Generate weighted ranks of two conflicting histories, preserving fixed cost.

    A rank is only a proposal. The upper bound tests the actual mask on every
    history. The lower bound still comes from one whole-history relaxation.
    """
    n = max(len(first.release), len(second.release))
    x = first.release + (0,) * (n - len(first.release))
    y = second.release + (0,) * (n - len(second.release))
    for wt in [*range(1, 33), *(1 << power for power in range(6, 17))]:
        yield sorted(range(1, n + 1), key=lambda j: (-4096 * x[j - 1] - wt * y[j - 1], j))[:k]


def program(group, spec, loss):
    """A constructive upper bound and lower bounds from single-trace relaxations.

    The solver never labels an unresolved gap an optimum. The same ordered
    list is installed on all units, with one-based indices after the screen.
    """
    threshold = allowance(spec)
    ratings = [(x, x.optimum(threshold, loss)) for x in group]
    impossible = next((x for x, n in ratings if n is None), None)
    if impossible is not None:
        return dict(
            status="impossible",
            example=name(impossible),
            all_uah=spec.upper(impossible.cost(impossible.order(), loss)),
        )
    crucial, k = max(ratings, key=lambda v: (v[1], v[0].base))
    order = crucial.order()
    prior = spec.upper(crucial.cost(order[: k - 1], loss)) if k else None
    require(prior is None or prior >= spec.limit, "invalid lower bound")
    active = [r for r, n in ratings if n]

    def worst(mask):
        return max(((r.cost(mask, loss), r) for r in group), key=lambda v: v[0])

    candidates = [order[:k]]
    if k:
        # Exploit the most constrained exposures before adding any slot.
        for r, _ in sorted((v for v in ratings if v[1]), key=lambda v: -v[1])[:8]:
            if len(r.release) >= k:
                candidates.append(r.order()[:k])
    plan = min(candidates, key=lambda m: worst(m)[0])
    value, other = worst(order[:k])
    if value > threshold:
        for attempt in joint_order(crucial, other, k):
            if (
                max(crucial.cost(attempt, loss), other.cost(attempt, loss)) <= threshold
                and worst(attempt)[0] <= threshold
            ):
                plan = attempt
                break
    while True:
        peak, record = worst(plan)
        if peak <= threshold:
            break
        # Direct an extra observation toward the current worst uncovered trace.
        available = [j for j in record.order() if j not in plan and record.release[j - 1] > 0]
        require(available and active, "mask cannot improve")
        plan.append(available[0])
    if len(plan) > k:
        for j in reversed(plan.copy()):
            remaining = [p for p in plan if p != j]
            if worst(remaining)[0] <= threshold:
                plan = remaining
    peak, record = worst(plan)
    require(peak <= threshold and len(set(plan)) == len(plan) and len(plan) >= k, "bad plan")
    return dict(
        status="minimum" if k == len(plan) else "bounded",
        example=name(crucial),
        lower=k,
        one_fewer_uah=prior,
        offsets=sorted(plan),
        worst=name(record),
        upper_uah=spec.upper(peak),
    )


def certify(spec, mask, cases, loss):
    """Validate each chosen trace by explicitly dropping each occupied slot in turn."""
    threshold = allowance(spec)
    count = 0
    for c in cases:
        gains = {j: c.release[j - 1] for j in mask if j <= len(c.release)}
        area = c.base - sum(gains.values())
        require(area <= threshold, "uncovered")
        if loss:
            for missing in gains.values():
                count += 1
                require(spec.upper(area + missing) < spec.limit, "uncovered sample loss")
    return count


def row_group(cases, spec):
    table = []
    for interlock, drops in PROFILES:
        group = cases[interlock]
        plan = program(group, spec, drops)
        checks = 0
        if plan["status"] != "impossible":
            checks = certify(spec, plan["offsets"], group, drops)
        table.append(dict(interlock=interlock, dropped=drops, loss_checks=checks, **plan))
    return table


def repairable(cases, spec):
    """The largest coverable subgroup with a lost current reading and no extra latch.

    If all readings fail to certify a trace, no subset can do better. Retain
    these infeasible cases in the report. Never label partial coverage complete.
    """
    all_rows = cases[False]
    usable = [v for v in all_rows if v.cost(v.order(), 1) <= allowance(spec)]
    misses = [name(v) for v in all_rows if v.cost(v.order(), 1) > allowance(spec)]
    if not usable:
        return dict(excluded=misses, eligible=0)
    mask = program(usable, spec, 1)
    checks = certify(spec, mask["offsets"], usable, 1)
    return dict(excluded=misses, eligible=len(usable), plan=mask, loss_checks=checks)


def assemble(source):
    grades = read(ROOT / "cell/prune.json")
    groups = defaultdict(lambda: {False: [], True: []})
    rows = []
    for item in grades["cases"]:
        if not item["blocks"]:
            continue
        cell = item["cell"]
        source_rows = {
            v.sequence: v for v, _, _ in records(source.get(cell + ".mat"), int(cell[1:]))
        }
        for block in item["blocks"]:
            spec = Contract(item["required_mah"], block["nominal_a"])
            ids = [v["sequence"] for v in block["trials"]]
            data = {}
            for idle in (False, True):
                data[idle] = [make_budget(source_rows[j], spec, cell, idle) for j in ids]
                groups[spec][idle].extend(data[idle])
            rows.append(
                dict(
                    cell=cell,
                    first=ids[0],
                    sequence=ids,
                    limit_mah=spec.limit_mah,
                    nominal_a=spec.nominal_a,
                    idle_through_ms=[v.idle_ms for v in data[True]],
                    offers=row_group(data, spec),
                )
            )
    shared = []
    for spec, traces in sorted(groups.items(), key=lambda r: (r[0].limit_mah, r[0].nominal_a)):
        shared.append(
            dict(
                limit_mah=spec.limit_mah,
                nominal_a=spec.nominal_a,
                discharges=len(traces[False]),
                cells=sorted({t.unit for t in traces[False]}),
                offers=row_group(traces, spec),
                best_subset=repairable(traces, spec),
            )
        )
    summary = []
    for i, (idle, loss) in enumerate(PROFILES):
        plans = [v["offers"][i] for v in rows]
        summary.append(
            dict(
                interlock=idle,
                dropped=loss,
                counts=dict(Counter(r["status"] for r in plans)),
                zero=sum(r.get("offsets") == [] for r in plans),
                loss_checks=sum(r["loss_checks"] for r in plans),
            )
        )
    return dict(
        format="nullbench-field-retrofit/1",
        armed=False,
        reference=digest(grades),
        summary=summary,
        scope="retrospective masks for known histories",
        idle_upper_ua=IDLE_UA,
        blocks=rows,
        shared=shared,
    )


def run(folder, path, check):
    body = assemble(Archive("nasa", path))
    publish(folder / "cell/portfolio.json", body, check)
    print("retrofit", digest(body), body["summary"])
    for g in body["shared"]:
        print(
            g["limit_mah"],
            g["nominal_a"],
            g["discharges"],
            [(v["status"], v.get("lower"), len(v.get("offsets", []))) for v in g["offers"]],
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    opts = p.parse_args()
    run(opts.root, opts.from_dir, opts.check)


if __name__ == "__main__":
    main()
