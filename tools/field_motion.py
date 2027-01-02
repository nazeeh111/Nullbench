"""Recover the range of changes consistent with partial, unsynchronized 48-bit pulses.

Only a two-capture analysis of already qualified returns. A controller
buys columns of an eight-channel capture, a byte from each setting per
channel. All alternatives describe one contiguous pulse per revolution.
"""

from __future__ import annotations

import csv
import io
import itertools
import re
from functools import lru_cache

from nullbench.model import digest, require
from tools.field_gate import COLUMNS, OFFSETS
from tools.field_words import LANES

PERIOD = 48
ORDER = (*OFFSETS, 2, 5)
RADIUS = 5
FULL = (1 << PERIOD) - 1


def wrap(k):
    return (k + 24) % 48 - 24


def pulse(start, width):
    v = (1 << width) - 1
    return ((v << start) | (v >> (PERIOD - start))) & FULL


TEMPLATES = tuple((s, w, pulse(s, w)) for s in range(48) for w in range(19, 30))


@lru_cache(maxsize=32768)
def candidates(bits, mask):
    """All compatible rising phases, never select just the nearest one."""
    fit = {s for s, w, p in TEMPLATES if ((bits ^ p) & mask).bit_count() <= 1}
    labels = []
    if bits.bit_count() <= 1:
        labels.append("low")
    if (bits ^ mask).bit_count() <= 1:
        labels.append("high")
    if fit:
        labels.append("active")
    state = labels[0] if len(labels) == 1 else "ambiguous" if labels else "unsupported"
    return state, tuple(sorted(fit))


def explain(raw):
    require(
        type(raw) is list
        and len(raw) == 6
        and all(v is None or (type(v) is int and 0 <= v <= 255) for v in raw),
        "expected six byte positions",
    )
    mask = sum(255 << (8 * j) for j, b in enumerate(raw) if b is not None)
    bits = sum(b << (8 * j) for j, b in enumerate(raw) if b is not None)
    return candidates(bits, mask)


def changes(a, b):
    x, sa = explain(a)
    y, sb = explain(b)
    if x == y == "active":
        return "active", tuple(sorted({wrap(q - p) for p in sa for q in sb}))
    if x == y and x in ("high", "low"):
        return x, ()
    if "unsupported" in (x, y):
        return "unsupported", ()
    return "unresolved", ()


def decision(rows, target):
    """Allow one unstable control. Each qualified control may drift by one sample."""
    refs = [v for k, (s, v) in rows.items() if k not in target and s == "active"]
    votes = max(3, len(refs) - 1)
    valid = [
        g
        for g in range(-24, 24)
        if sum(any(abs(wrap(v - g)) <= 1 for v in values) for values in refs) >= votes
    ]
    results = []
    for k in target:
        state, delta = rows[k]
        if state != "active":
            results.append(dict(lane=k, status=state))
            continue
        if not valid:
            results.append(dict(lane=k, status="no-reference"))
            continue
        options = sorted((abs(wrap(d - g)), d, g) for d in delta for g in valid)
        small, big = options[0], options[-1]
        results.append(
            dict(
                lane=k,
                minimum=small[0],
                maximum=big[0],
                closest=list(small[1:]),
                furthest=list(big[1:]),
                status="moves"
                if small[0] > RADIUS
                else "within-band"
                if big[0] <= RADIUS
                else "unresolved",
            )
        )
    exact = all(r["status"] in {"moves", "within-band", "high", "low"} for r in results)
    # A control incompatible with all three models invalidates the experiment.
    bad = sorted(k for k, (s, _) in rows.items() if s == "unsupported")
    uncertain = sorted(k for k, (s, _) in rows.items() if k not in target and s == "unresolved")
    return dict(
        result=results,
        references=len(refs),
        shifts=valid,
        required=votes,
        unsupported=bad,
        unresolved_controls=uncertain,
        settled=exact and not bad and not uncertain and bool(valid),
    )


def parse(raw):
    require(
        type(raw) is bytes and 0 < len(raw) <= 8192 and b"\x00" not in raw, "expected paired CSV"
    )
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(
        next(reader, []) == ["setting", *COLUMNS], "expected setting,offset,lane8 through lane15"
    )
    data = {}
    for row in reader:
        require(
            len(row) == 10 and row[0] in ("0", "1") and row[1] in tuple("012345"), "bad paired row"
        )
        key = int(row[0]), int(row[1])
        require(key not in data, "duplicate setting or byte")
        require(
            all(
                s == "" or (re.fullmatch(r"0|[1-9][0-9]{0,2}", s) and int(s) <= 255)
                for s in row[2:]
            ),
            "expected unsigned byte or known erasure",
        )
        data[key] = [int(s) if s else None for s in row[2:]]
    return data


def partial(data, selected, target):
    rows = {}
    for k in LANES:
        pair = [[data[i, j][k - 8] if j in selected else None for j in range(6)] for i in range(2)]
        if any(x.count(None) > 7 - len(selected) for x in pair):
            raise ValueError("more than one erased byte per lane at a setting")
        rows[k] = changes(*pair)
    return decision(rows, target)


def plan():
    return dict(
        format="nullbench-motion/1",
        armed=False,
        period_bits=PERIOD,
        order=list(ORDER),
        rise_change_limit=RADIUS,
        levels=["high", "low", "active"],
        high_duration=[19, 29],
        flipped_bits=1,
        erased_bytes=1,
        unit="byte per lane per setting",
        bit_order="least significant first",
        settings=2,
        lanes=list(LANES),
        minimum_controls=3,
        maximum_control_drift=1,
        maximum_control_outliers=1,
        requires="qualified pulse model, separate settings, same routing and simultaneous controls",
    )


def analyze(data, first=8, grid=False):
    require(type(first) is int and first in (8, 10, 12, 14), "select the first lane of a pair")
    target = (first, first + 1)
    supplied = len(data) // 2
    require(
        supplied in (4, 5, 6) and set(data) == set(itertools.product((0, 1), ORDER[:supplied])),
        "supply both settings for exactly a 4, 5 or 6 byte prefix",
    )
    # A full offline record must satisfy the loss contract even if a shorter prefix would stop.
    for q in (0, 1):
        for i in range(8):
            require(
                sum(data[q, j][i] is None for j in ORDER[:supplied]) <= 1,
                "more than one erased byte per lane at a setting",
            )
    attempts = []
    for n in range(4, supplied + 1):
        current = partial(data, ORDER[:n], target)
        attempts.append(dict(positions=list(ORDER[:n]), **current))
        if current["settled"]:
            break
    output = dict(
        format="nullbench-motion-result/1",
        armed=False,
        contract=digest(plan()),
        pair=list(target),
        steps=attempts,
        bytes=len(attempts[-1]["positions"]) * 16,
        request=ORDER[supplied]
        if not current["settled"] and supplied < 6 and not current["unsupported"]
        else None,
        action="review" if current["settled"] else "extend" if supplied < 6 else "hold",
    )
    if current["unsupported"]:
        output["action"] = "hold"
    if supplied > len(attempts[-1]["positions"]):
        extra = partial(data, ORDER[:supplied], target)
        output["supplemental"] = extra
        if not extra["settled"]:
            output["action"] = "hold"
    if grid:
        require(supplied == 6, "complete captures needed for retrospective comparison")
        complete = partial(data, ORDER, target)
        status = lambda row: [v["status"] for v in row["result"]]
        if current["settled"]:
            require(
                not complete["settled"] or status(complete) == status(current),
                "inconsistent refinement",
            )
        choices = []
        for n in range(4, 7):
            for js in itertools.combinations(range(6), n):
                candidate = partial(data, js, target)
                if (
                    candidate["settled"]
                    and complete["settled"]
                    and status(candidate) == status(complete)
                ):
                    choices.append(list(js))
        output.update(
            full=complete, hindsight=choices[0] if choices else None, eligible=len(choices)
        )
    return output


def witness(data, report):
    """Produce explicit pulse alignments on each side of an ambiguous boundary."""
    step = report["steps"][-1]
    js = step["positions"]
    target = report["pair"]

    def fits(k, q):
        words = [data[q, j][k - 8] if j in js else None for j in range(6)]
        result = {}
        for start, width, p in TEMPLATES:
            cost = sum(
                (v ^ ((p >> (8 * i)) & 255)).bit_count()
                for i, v in enumerate(words)
                if v is not None
            )
            if cost <= 1:
                result[start] = (width, cost)
        return result

    def construct(k, g, d=None):
        a, b = fits(k, 0), fits(k, 1)
        options = [
            (abs(wrap(y - x - g)), x, y) for x in a for y in b if d is None or wrap(y - x) == d
        ]
        if not options:
            return None
        drift, x, y = min(options)
        return dict(lane=k, first=[x, *a[x]], second=[y, *b[y]], movement=drift)

    examples = []
    if step["unsupported"] or step["unresolved_controls"]:
        return examples
    for r in step["result"]:
        if r["status"] == "unresolved" and "closest" in r:
            pair = []
            for d, g in (r["closest"], r["furthest"]):
                ref = [construct(k, g) for k in LANES if k not in target]
                ref = [x for x in ref if x]
                require(
                    sum(v["movement"] <= 1 for v in ref) >= step["required"], "unverified controls"
                )
                pair.append(dict(origin=g, target=construct(r["lane"], g, d), references=ref))
            examples.append(pair)
    return examples
