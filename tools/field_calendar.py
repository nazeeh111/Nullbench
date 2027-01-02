"""Give a fixed, shared appointment list full hindsight as a cost comparison.

This is an optimistic design comparator for a restricted policy family. It
cannot choose separate schedules by cell, measured state or temperature.
"""

from __future__ import annotations

from collections import Counter
from itertools import groupby

from tools.field_agent import BUDGET, assess
from tools.field_pair import BASE, first_run

WINDOW = 30


def menu(cases, window=WINDOW):
    clocks = []
    for series in cases:
        rows = series["margins"]
        first = first_run([x[2] < 0 for x in rows])
        clocks.append(None if first is None else first + BASE - 2)
    last = BASE + max(len(c["margins"]) for c in cases)
    for t in range(BASE - 1, last):
        available = complete = positive = timely = 0
        for j, (case, onset) in enumerate(zip(cases, clocks, strict=True)):
            rows = case["margins"]
            if t - BASE >= len(rows):
                continue
            mask = 1 << j
            available |= mask
            assay = assess(rows, t - BASE)
            if assay["status"] == "incomplete":
                continue
            complete |= mask
            if assay["status"] == "confirmed":
                positive |= mask
                if t + 3 - onset <= window:
                    timely |= mask
        yield t, (available, complete, positive, timely)


def runs(cases, window=WINDOW):
    groups = []
    for key, items in groupby(menu(cases, window), key=lambda row: row[1]):
        ticks = [r[0] for r in items]
        if key[2]:
            groups.append((ticks[0], ticks[-1], key))
    return groups


def optimize(cases, allowance, forgive=False, window=WINDOW):
    """One earliest representative of each feasible combination of intervals.

    No two appointments in a constant interval can add a success. Moving
    an appointment left within its interval, up to the previous block end,
    keeps its contribution and never obstructs a later appointment.
    """
    groups = runs(cases, window)
    solutions = {}
    analyzed = Counter()

    def recurse(start, plan, spent, done, quick):
        analyzed[len(plan)] += 1
        outcome = (done.bit_count(), quick.bit_count())
        offer = (spent, plan)
        if outcome not in solutions or offer < solutions[outcome]:
            solutions[outcome] = offer
        if len(plan) == BUDGET:
            return
        for i in range(start, len(groups)):
            lo, hi, (appear, complete, success, fast) = groups[i]
            chosen = max(lo, plan[-1] + 3) if plan else lo
            if chosen > hi or not (success & ~done):
                continue
            asked = ((complete if forgive else appear) & ~done).bit_count()
            recurse(i + 1, plan + (chosen,), spent + asked, done | success, quick | (fast & ~done))

    recurse(0, (), 0, 0, 0)

    def best(coordinate, limit):
        feasible = [(k, v) for k, v in solutions.items() if v[0] <= limit]
        (score, timely), (price, slots) = min(
            feasible, key=lambda x: (-x[0][coordinate], -x[0][1 - coordinate], x[1])
        )
        return dict(orders=price, visits=list(slots), confirmed=score, timely=timely)

    frontier = []
    for limit in range(len(cases) * BUDGET + 1):
        winner = best(0, limit)
        if not frontier or winner["confirmed"] != frontier[-1]["confirmed"]:
            frontier.append(winner)
    return dict(
        intervals=len(groups),
        representatives=sum(analyzed.values()),
        allowance=allowance,
        best=best(0, allowance),
        timely=best(1, allowance),
        frontier=frontier,
    )


def reference(dataset, feedback):
    counts = feedback["summary"]["totals"]
    budget = counts["orders"]
    score = counts.get("confirmed", 0)
    early = sum(r["delay"] is not None and r["delay"] <= WINDOW for r in feedback["cases"])
    data = dataset["series"]
    return dict(
        deadlines=[
            dict(
                window=t,
                feedback=sum(r["delay"] is not None and r["delay"] <= t for r in feedback["cases"]),
                fixed=optimize(data, budget, window=t)["timely"],
            )
            for t in (5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 90)
        ],
        window=WINDOW,
        reference=dict(orders=budget, confirmed=score, timely=early),
        shared=optimize(data, budget),
        free_incomplete=optimize(data, budget, True),
    )
