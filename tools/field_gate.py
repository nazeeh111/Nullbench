"""Passive four-word return checks with a write-once receipt for existing captures."""

from __future__ import annotations

import csv
import io
import re
from functools import lru_cache

from nullbench.model import digest, require
from tools.field_source import sha
from tools.field_words import LANES, recipe, screen

COLUMNS = ["offset", *[f"lane{k}" for k in LANES]]
OFFSETS = (0, 1, 3, 4)


def settings():
    return recipe(dict(status="minimum", offsets=list(OFFSETS)))


@lru_cache(maxsize=1)
def legal():
    """Project every 19–29 run signal onto the four retained bytes."""

    def extend(n, word, bit):
        for length in range(1 if n == 0 else 19, 30):
            if n + length >= 40:
                if 40 - n <= 29:
                    yield word | (((1 << (40 - n)) - 1) << n if bit else 0)
                break
            yield from extend(n + length, word | (((1 << length) - 1) << n if bit else 0), not bit)

    return frozenset((v & 65535) | ((v >> 8) & 0xFFFF0000) for b in (0, 1) for v in extend(0, 0, b))


def compatible(values):
    mask = sum(255 << (8 * j) for j, v in enumerate(values) if v is not None)
    bits = sum((v or 0) << (8 * j) for j, v in enumerate(values))
    return any(((bits ^ v) & mask).bit_count() <= 1 for v in legal())


def evaluate(raw):
    require(type(raw) is bytes and 0 < len(raw) <= 4096 and b"\0" not in raw, "bad packet size")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(next(reader, []) == COLUMNS, "expected offset,lane8 through lane15 in order")
    values = {}
    for row in reader:
        require(
            len(row) == len(COLUMNS) and row[0] in {str(i) for i in OFFSETS},
            "unexpected offset or wrong column count",
        )
        index = int(row[0])
        require(index not in values, "repeated offset")
        samples = []
        for item in row[1:]:
            if item == "":
                samples.append(None)
            else:
                require(
                    re.fullmatch(r"(?:0|[1-9][0-9]{0,2})", item) and int(item) <= 255,
                    "use decimal bytes or an empty field for a known erasure",
                )
                samples.append(int(item))
        values[index] = samples
    result = screen(values, settings())
    incompatible = [
        str(k)
        for j, k in enumerate(LANES)
        if result["returns"][str(k)] == "switching"
        and not compatible([values[i][j] for i in OFFSETS])
    ]
    if incompatible:
        result["disposition"] = "hold"
    return dict(
        format="nullbench-returns/1",
        incompatible=incompatible,
        **result,
        source=sha(raw),
        loss=[sum(row[i] is None for row in values.values()) for i in range(8)],
        assumptions=[
            "qualified routing and stimulus",
            "live runs of 19 through 29 samples",
            "at most one erased byte and one flipped bit per lane",
        ],
        limits="activity check only, review timing separately",
    )


def compare(before, after):
    """Return a paired result without inferring cause from transitions."""
    records = [evaluate(raw) for raw in (before, after)]
    first, second = records
    require(first["source"] != second["source"], "repeated capture file")
    # An identical short pattern can be legitimate. Require an observable
    # change before reporting a change in compatibility class.
    found = [k for k, s in first["returns"].items() if s != "switching"]
    restored = [k for k in found if second["returns"][k] == "switching"]
    lost = [k for k, s in second["returns"].items() if s != "switching" and k not in found]
    controls = [k for k in first["returns"] if k not in found and k not in lost]
    return dict(
        format="nullbench-return-comparison/1",
        armed=False,
        first=first,
        repeat=second,
        changes_to_switching=restored,
        changes_to_constant=lost,
        switching_controls=controls,
        consistent_with_recovery=(
            bool(found)
            and found == restored
            and bool(controls)
            and not lost
            and first["disposition"] == "inspect"
            and second["disposition"] == "activity-only"
        ),
        scope="one pair, check acquisition identity and trial conditions independently",
        receipts=[digest(v) for v in records],
    )
