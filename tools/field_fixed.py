"""Compile a monotone one-knee decoder for an averaged 12-bit analog link.

Each integer input is a sum of 64 raw codes. Outputs are in 1/256 of
a DAC command. Fitting sees calibration data only. No dynamic actuation.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_adc import FILES, Converters, parse
from tools.field_source import ROOT, publish, sha

TOP = 4095 * 64
GOAL = 2 * 256
CAP = 4095


def round_x(value):
    """Round a thousandth-count measurement to a legal 64-sample sum."""
    return max(0, min(TOP, (value * 64 + 500) // 1000))


def bands(points, guard):
    require(type(guard) is int and guard >= 0, "invalid guard")
    return [(round_x(p.x - guard), round_x(p.x + guard), p.index * 256) for p in points]


def ceilings(q, delta, distance):
    """Necessary bound from any two constraints on one side of the knee."""
    if distance <= 0:
        return 0, CAP
    # For any shared intercept the floor difference has magnitude
    # within one LSB of the real difference. Over-inclusion is safe.
    a = (delta - 2 * GOAL - 1) << q
    b = (delta + 2 * GOAL + 1) << q
    return max(0, -(-a // distance)), min(CAP, b // distance)


def sides(cases, knee, q, right):
    """All slopes that could meet the error target, with their complete K constraints."""
    checks = []
    for lo, hi, expected in cases:
        if right and hi >= knee:
            checks.append((max(lo, knee) - knee, hi - knee, expected))
        if not right and lo <= knee:
            checks.append((lo - knee, min(hi, knee) - knee, expected))
    if not checks:
        return []
    small = min(checks)
    big = max(checks)
    low, high = ceilings(q, big[2] - small[2], big[0] - small[0])
    answers = []
    for m in range(low, high + 1):
        lower, upper = 0, 65535
        # The common offset must be within R of every y - floor(m*x/2^q).
        # Return the raw extrema. The crossing and storage interval are exact.
        a = -(10**10)
        b = 10**10
        for x, y, target in checks:
            a = max(a, target - ((m * x) >> q))
            b = min(b, target - ((m * y) >> q))
            if a - b > 2 * GOAL or a > upper + GOAL or b < lower - GOAL:
                break
        else:
            answers.append((m, a, b))
    return answers


def fit(points, guard=4000):
    require(
        len(points) == 256 and all(p.index == j and p.y == j * 1000 for j, p in enumerate(points)),
        "expected full loop",
    )
    cases = bands(points, guard)
    counts = []
    for shift in range(13):
        best = None
        feasible = 0
        for slot in range(1, 32):
            knee = slot * 128 * 64
            left = sides(cases, knee, shift, False)
            if not left:
                continue
            right = sides(cases, knee, shift, True)
            for m, a, b in left:
                for n, c, d in right:
                    lo = max(a, c)
                    hi = min(b, d)
                    k = min(65535, max(0, (lo + hi) // 2))
                    distance = max(lo - k, k - hi)
                    if distance > GOAL:
                        continue
                    feasible += 1
                    key = (distance, slot, m, n, k)
                    if best is None or key < best:
                        best = key
        counts.append(feasible)
        if best is not None:
            distance, slot, left, right, anchor = best
            return dict(
                format="nullbench-monotone-loop/1",
                shift=shift,
                knee_slot=slot,
                slopes=[left, right],
                anchor=anchor,
                training_radius_q8=distance,
                compatible_shapes=counts,
                guard_milli=guard,
            )
    return None


def validate(model):
    require(
        model["format"] == "nullbench-monotone-loop/1"
        and type(model["shift"]) is int
        and 0 <= model["shift"] <= 12
        and type(model["knee_slot"]) is int
        and 1 <= model["knee_slot"] < 32
        and type(model["anchor"]) is int
        and 0 <= model["anchor"] <= 65535
        and len(model["slopes"]) == 2
        and all(type(s) is int and 0 <= s <= CAP for s in model["slopes"]),
        "invalid decoder",
    )


def estimate(model, ticks, clamp=True):
    require(type(ticks) is int and 0 <= ticks <= TOP, "invalid average")
    distance = ticks - model["knee_slot"] * 128 * 64
    m = model["slopes"][int(distance >= 0)]
    value = model["anchor"] + ((m * distance) >> model["shift"])
    return min(255 * 256, max(0, value)) if clamp else value


def proof(model):
    validate(model)
    old = estimate(model, 0)
    start = old
    step = 0
    for ticks in range(1, TOP + 1):
        present = estimate(model, ticks)
        require(0 <= old <= present <= 65280, "reversal")
        step = max(step, present - old)
        old = present
    return dict(
        positions=TOP + 1,
        first_q8=start,
        last_q8=old,
        max_step_q8=step,
        worst_product=TOP * max(model["slopes"]),
        reversals=0,
    )


def assess(model, points, guard, clamp=True):
    validate(model)
    worst = -1
    misses = []
    for lo, hi, target in bands(points, guard):
        e = max(abs(estimate(model, k, clamp) - target) for k in (lo, hi))
        if e > worst:
            worst = e
            anchor = target // 256
        if e > GOAL:
            misses.append(target // 256)
    return dict(worst_q8=worst, worst_index=anchor, misses=misses, settings=len(points))


def cpp(m):
    validate(m)
    a, b = m["slopes"]
    return f"""// Generated from the calibration sweep by tools.field_fixed.
// Signed floor division is explicit for portability across C++17 targets.
// Returns the estimated command times 256, or -1 for an invalid input.
#include <cstdint>

std::int32_t field_decode(std::int32_t sum64) {{
    if (sum64 < 0 || sum64 > 262080) return -1;
    const std::int32_t delta = sum64 - {m["knee_slot"] * 128 * 64};
    const std::int32_t term = delta * (delta < 0 ? {a} : {b});
    constexpr std::int32_t scale = {1 << m["shift"]};
    const std::int32_t correction = term >= 0 ? term / scale : -((-term + scale - 1) / scale);
    const std::int32_t value = {m["anchor"]} + correction;
    return value < 0 ? 0 : (value > 65280 ? 65280 : value);
}}
""".encode()


def run(folder, path, check):
    a = Converters("loop", path)
    calibrated = read(ROOT / "adc/discovery.json")["plans"]["loop"]
    raw = a.get(FILES["loop"][0])
    require(sha(raw) == calibrated["file"], "wrong calibration")
    first = parse("loop", raw)[0]
    model = fit(first)
    require(model is not None, "no monotone decoder")
    oracle = assess(model, first, 4000, False)
    require(oracle["worst_q8"] == model["training_radius_q8"] <= GOAL, "guard error")
    code = cpp(model)
    # The prior verification file was public to this follow-up study.
    # This evaluates an engineering correction, not another holdout.
    raw2 = a.get(FILES["loop"][1])
    require(
        sha(raw2) == read(ROOT / "adc/verification.json")["results"]["loop"]["file"]
        and raw2 != raw,
        "wrong follow-up",
    )
    second = parse("loop", raw2)[0]
    result = dict(
        format="nullbench-field-integer/1",
        armed=False,
        calibration=sha(raw),
        evaluation=sha(raw2),
        model=model,
        reference=oracle,
        full=proof(model),
        native=sha(code),
        replay=[dict(guard_milli=u, **assess(model, second, u)) for u in (0, 4000, 9000, 12000)],
    )
    publish(folder / "adc/fixed.json", result, check)
    print(digest(result))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.out, a.from_dir, a.check)


if __name__ == "__main__":
    main()
