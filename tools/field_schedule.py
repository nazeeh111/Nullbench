"""Compile a minimum fixed byte schedule for a bounded-run gate return.

Only passive logical positions are produced. The caller qualifies the fixture.
"""

from __future__ import annotations

import argparse
import itertools
from collections import deque
from functools import lru_cache

from nullbench.model import canonical, digest, require

WIDTH = 12
BITS = 8 * WIDTH


def _bounds(lo, hi):
    require(
        type(lo) is int and type(hi) is int and 1 <= lo <= hi <= BITS,
        "use integer run limits in 1..96",
    )


def _positions(offsets):
    require(
        type(offsets) in (list, tuple)
        and 1 <= len(offsets) <= WIDTH
        and all(type(j) is int and 0 <= j < WIDTH for j in offsets)
        and list(offsets) == sorted(set(offsets)),
        "choose distinct sorted offsets from 0 through 11",
    )


def _minimum(lo, hi, kept, width, *, show=False):
    """Shortest path through alternating runs. A run at either end may be clipped."""
    if width <= hi:
        return (0, "0" * width) if show else 0
    # cost[b][t] ends a run of symbol b at t (an exclusive sample index).
    # The queue stores the cheapest predecessor plus the fixed cost of
    # starting the next run there, for lengths in [lo,hi].
    price = [0]
    chosen = set(kept)
    for i in range(width):
        price.append(price[-1] + int(i // 8 in chosen))
    pref = ([0] * (width + 1), price)
    cost = ([0], [0])
    back = ([], [])
    queues = (deque(), deque())
    for t in range(1, width + 1):
        for b in (0, 1):
            q = queues[b]
            if t == width:
                # The final run may stop anywhere within its first lo samples.
                candidates = range(max(1, t - hi), t)
                q.clear()
            else:
                candidates = (t - lo,) if t > lo else ()
            for j in candidates:
                a = cost[1 - b][j] - pref[b][j]
                while q and q[-1][0] >= a:
                    q.pop()
                q.append((a, j))
            while q and q[0][1] < t - hi:
                q.popleft()
            # One initial run of either symbol can start partway through.
            u, j = (0, 0) if t <= hi and (not q or q[0][0] >= 0) else q[0]
            cost[b].append(u + pref[b][t])
            if show:
                back[b].append(j)
    best = min(cost[0][-1], cost[1][-1])
    if not show:
        return best
    t = width
    b = int(cost[1][t] < cost[0][t])
    bits = []
    while t:
        j = back[b][t - 1]
        bits.append(str(b) * (t - j))
        b = 1 - b
        t = j
    return best, "".join(bits[::-1])


def _compact(kept):
    return tuple(j - kept[0] for j in kept)


def _judge(lo, hi):
    @lru_cache(maxsize=1 << WIDTH)
    def minimum(indices):
        return _minimum(lo, hi, indices, 8 * (indices[-1] + 1)) if indices else 0

    def measure(offsets):
        return min(
            (minimum(_compact(tuple(j for j in offsets if j != lost))), lost) for lost in offsets
        )

    return measure


def explain(lo, hi, offsets):
    """Give an extremal live string, plus an ambiguous observation if one exists."""
    _bounds(lo, hi)
    _positions(offsets)
    score, lost = _judge(lo, hi)(offsets)
    kept = [j for j in offsets if j != lost]
    cost, src = _minimum(lo, hi, kept, BITS, show=True)
    require(score == cost, "inconsistent shift")
    result = dict(distance=score, offsets=list(offsets), lost=lost, live=src)
    if score < 3:
        bits = "".join(src[j * 8 : j * 8 + 8] for j in kept)
        # Flip one of the two differing samples to make a common observation.
        common = bits.replace("1", "0", 1) if score == 2 else bits
        result.update(ambiguous=common)
    return result


def _choices(k):
    if k == 1:
        yield (0,)
        return
    for end in range(k - 1, WIDTH):
        for middle in itertools.combinations(range(1, end), k - 2):
            yield (0, *middle, end)


def solve(lo, hi):
    """Minimize purchased words, span, then lexicographic order."""
    _bounds(lo, hi)
    measure = _judge(lo, hi)
    lower = []
    last = None
    result = dict(
        format="nullbench-gate-schedule/1",
        armed=False,
        run_samples=[lo, hi],
        width_words=WIDTH,
        known_erasure=1,
        bit_errors=1,
        cheaper=lower,
    )
    for k in range(1, WIDTH + 1):
        checked = []
        best = -1
        winner = None
        for offsets in _choices(k):
            score, lost = measure(offsets)
            if score >= 3:
                return dict(
                    **result,
                    status="minimum",
                    offsets=list(offsets),
                    distance=score,
                    earlier_at_price=len(checked),
                    prior=explain(lo, hi, last) if last else None,
                )
            checked.append([list(offsets), score, lost])
            if score > best:
                best = score
                winner = offsets
        last = winner
        lower.append(
            dict(words=k, normalized=len(checked), best_distance=best, evaluations=digest(checked))
        )
    return dict(
        **result, status="unresolved", offsets=None, distance=None, prior=explain(lo, hi, last)
    )


def _below_three(lo, hi, kept):
    """Independent decision by bit-level automaton. Bit i represents a run of i+1."""
    # Before the first sample any compatible length is possible for the
    # containing run. A later run must start from length one.
    cap = (1 << hi) - 1
    shift = lo - 1
    states = [(cap, 0), (0, cap), (0, 0)] if 0 in kept else [(cap, cap), (0, 0), (0, 0)]
    previous = states
    for i in range(1, BITS):
        paid = i // 8 in kept
        states = []
        for k in range(3):
            a, b = previous[k]
            z = ((a << 1) & cap) | int(bool(b >> shift))
            a, b = previous[k - paid] if k >= paid else (0, 0)
            o = ((b << 1) & cap) | int(bool(a >> shift))
            states.append((z, o))
        previous = states
    return any(a or b for a, b in states)


def verify(plan):
    """Recheck the winning mask and every cheaper one by an unrelated recurrence."""
    lo, hi = plan["run_samples"]
    require(digest(solve(lo, hi)) == digest(plan), "different plan")
    prior = plan["prior"]
    require(
        len(prior["offsets"]) == plan["cheaper"][-1]["words"]
        and prior["distance"] == plan["cheaper"][-1]["best_distance"]
        and len(prior["offsets"]) == (len(plan["offsets"]) - 1 if plan["offsets"] else WIDTH),
        "wrong counterexample price",
    )

    @lru_cache(maxsize=1 << WIDTH)
    def fails(kept):
        return _below_three(lo, hi, frozenset(kept))

    for k in range(1, WIDTH + 1):
        for offsets in _choices(k):
            if not any(fails(_compact(tuple(j for j in offsets if j != lost))) for lost in offsets):
                require(list(offsets) == plan["offsets"], "different minimum")
                return True
    require(plan["offsets"] is None, "no decisive mask")
    return True


def audit():
    for lo, hi, required, distance in [
        (19, 29, [0, 1, 3, 4], 3),
        (18, 30, list(range(6)), 10),
        (12, 36, list(range(6)), 4),
    ]:
        plan = solve(lo, hi)
        require(plan["offsets"] == required and plan["distance"] == distance, "wrong schedule")
        verify(plan)
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("minimum", type=int)
    p.add_argument("maximum", type=int)
    p.add_argument("--explain", type=int, nargs="+", metavar="OFFSET", help="test given offsets")
    p.add_argument("--verify", action="store_true", help="independently verify optimization")
    a = p.parse_args()
    if a.explain:
        require(not a.verify, "verify applies to schedule optimization")
        result = explain(a.minimum, a.maximum, a.explain)
    else:
        result = solve(a.minimum, a.maximum)
        if a.verify:
            verify(result)
    print(canonical(result))


if __name__ == "__main__":
    main()
