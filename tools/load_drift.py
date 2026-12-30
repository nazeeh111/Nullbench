"""Minimum modeled price for a continuous resonance drift interval.

The guarantee is conditional on the circuit family and *one* common drift
per repeat, fixed during all captures. The frequency error can vary per test.
See docs/LOAD-METHOD.md for why we can discard billions of candidate paths.
"""

from __future__ import annotations

import heapq
from bisect import bisect_right
from fractions import Fraction as Q
from math import floor

from nullbench.model import digest, require
from tools.load_bench import _compile
from tools.load_plan import MILLION, integer, timing
from tools.load_seek import seek


def candidates(spec, forecast):
    for row in forecast["offers"]:
        if row["band"]:
            recipe = next(r for r in spec["recipes"] if r["id"] == row["recipe"])
            item = next(m for m in spec["menu"] if m["ohm"] == row["ohm"])
            yield tuple(row["band"]), recipe, item


def contract(ppm, millihz):
    span = Q(integer(ppm, 0, 200000), MILLION)
    wobble = Q(integer(millihz, 0, 1000), 1000)
    return 1 - span, 1 + span, wobble


def options(spec, domain, table, reach, wobble, low):
    """Dominating extension for each recipe and load, at any covered prefix."""
    for (a, b), recipe, m in table:
        h = min(domain["high_hz"], floor(b * reach - wobble))
        # Use only source setpoints in the declared band. Exclude installed tones,
        # even though they have only been measured with the original pilot loads.
        while h in spec["hz"]:
            h -= 1
        if h < domain["low_hz"]:
            continue
        left, right = (h + wobble) / b, (h - wobble) / a
        if left > reach or right < reach or (right == reach and reach != low):
            continue
        price = timing(spec, h, recipe, m)["cost_us"]
        yield right, (h, recipe["id"], m["ohm"], price)


def search(spec, domain, table, low, high, wobble, cap):
    """Dijkstra sweep. Settled prefixes in price order prune every shorter reach."""
    queue = [(0, (), low)]
    frontier = []
    record = low - 1
    while queue:
        price, path, reach = heapq.heappop(queue)
        if reach >= high and path:
            return "complete", path, [entry for entry in frontier if entry[0] < price]
        if reach <= record:
            continue
        if len(frontier) >= cap:
            return "budget", (), frontier
        record = reach
        frontier.append([price, str(reach)])
        for right, option in options(spec, domain, table, reach, wobble, low):
            if right > reach or high == low:
                heapq.heappush(queue, (price + option[-1], (*path, option), right))
    return "gap", (), frontier


def check_receipt(result, spec, domain, forecast):
    """Check both a covering chain and a lower bound. No search is rerun.

    Every cheaper prefix has a dominating certificate label. Check closure of
    these labels under the best attainable extension for each load and recipe.
    """
    low, high, wobble = contract(result["ppm"], result["source_millihz"])
    table = list(candidates(spec, forecast))
    require(result["forecast"] == digest(forecast), "different calibrated intervals")
    status = result["status"]
    require(status in ("complete", "gap", "budget"), "unknown cover status")
    cost = 0
    reach = low
    for action in result["tests"]:
        step = tuple(action[k] for k in ("hz", "recipe", "ohm", "cost_us"))
        right = dict((item, x) for x, item in options(spec, domain, table, reach, wobble, low)).get(
            step
        )
        require(right is not None and str(right) == action["through"], "uncovered resonance shift")
        reach = right
        cost += step[-1]
    done = status == "complete"
    require(
        (done and result["tests"] and reach >= high and cost == result["cost_us"])
        or (not done and not result["tests"] and result["cost_us"] is None),
        "incorrect cover",
    )
    frontier = [(p, Q(x)) for p, x in result["lower"]]
    require(frontier and frontier[0] == (0, low), "missing initial prefix")
    if status == "budget":
        return
    prices = [k for k, v in frontier]
    for i, (price, right) in enumerate(frontier):
        require(
            (i == 0 or (price >= prices[i - 1] and right > frontier[i - 1][1]))
            and (not done or price < cost)
            and (right < high or i == 0 == high - low),
            "invalid lower envelope",
        )
        for x, item in options(spec, domain, table, right, wobble, low):
            bill = price + item[-1]
            if done and bill >= cost:
                continue
            j = bisect_right(prices, bill) - 1
            require(x < high and j >= 0 and frontier[j][1] >= x, "incomplete price proof")


def cover(case, domain, ppm, source_millihz=50, cap=20000):
    low, high, wobble = contract(ppm, source_millihz)
    integer(cap, 1, 100000)
    forecast = seek(case, domain)
    require("offers" in forecast, "a consistent resonator model is required")
    table = list(candidates(case.spec, forecast))
    status, path, labels = search(case.spec, domain, table, low, high, wobble, cap)
    tests = []
    reach = low
    for step in path:
        x = next(
            end for end, v in options(case.spec, domain, table, reach, wobble, low) if v == step
        )
        tests.append(
            dict(hz=step[0], recipe=step[1], ohm=step[2], cost_us=step[-1], through=str(x))
        )
        reach = x
    total = sum(t["cost_us"] for t in tests) if tests else None
    result = dict(
        format="nullbench-drift-cover/1",
        forecast=digest(forecast),
        ppm=ppm,
        source_millihz=source_millihz,
        status=status,
        cost_us=total,
        tests=tests,
        lower=labels,
    )
    check_receipt(result, case.spec, domain, forecast)
    return result


def programs(case, domain, result):
    forecast = seek(case, domain)
    check_receipt(result, case.spec, domain, forecast)
    require(result["status"] == "complete", "incomplete drift schedule")
    return [_compile(case, t, "conditional-drift", digest(result)) for t in result["tests"]]


def independent_price(spec, domain, forecast, ppm, source_millihz=50):
    """Exhaustive alternative. Add *every* useful frequency and relax by left endpoint.

    The active min heap contains already started chains ending to the right
    of the current start. The cheapest such chain can be extended across
    the current interval. All comparisons use rational endpoints.
    """
    lo, hi, w = contract(ppm, source_millihz)
    options_all = []
    for (a, b), r, m in candidates(spec, forecast):
        for h in range(domain["low_hz"], domain["high_hz"] + 1):
            if h in spec["hz"]:
                continue
            start, end = Q(h + w, b), Q(h - w, a)
            if start <= min(hi, end) and end >= lo:
                options_all.append((start, end, timing(spec, h, r, m)["cost_us"]))
    heap = []
    finish = None
    for start, end, price in sorted(options_all):
        while heap and heap[0][1] < start:
            heapq.heappop(heap)
        if start <= lo:
            amount = price
        elif heap:
            amount = price + heap[0][0]
        else:
            continue
        if end >= hi:
            finish = amount if finish is None else min(finish, amount)
        heapq.heappush(heap, (amount, end))
    return finish, len(options_all)
