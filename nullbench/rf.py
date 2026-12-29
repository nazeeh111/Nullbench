"""Read measured 50-ohm two-port data without fitting or interpolation."""

from __future__ import annotations

import hashlib
import math
from decimal import Decimal
from pathlib import Path

from .model import number, read, require


def touchstone(path):
    """Strict Touchstone 1 subset, one frequency and four complex pairs per row."""
    data = []
    header = None
    for line in Path(path).read_text(encoding="ascii").splitlines():
        words = line.partition("!")[0].strip().upper().split()
        if not words:
            continue
        if words[0] == "#":
            require(
                header is None
                and not data
                and len(words) == 6
                and words[2] == "S"
                and words[3] in ("DB", "RI", "MA")
                and words[4] == "R"
                and Decimal(words[5]) == 50,
                "expected 50 ohm S parameters",
            )
            header = words
            continue
        require(header and len(words) == 9, "single-row Touchstone 1 two-port required")
        scale = {"GHZ": 10**9, "MHZ": 10**6, "KHZ": 10**3, "HZ": 1}
        h = Decimal(words[0]) * scale[header[1]]
        require(
            h == int(h) and h > 0 and (not data or h > data[-1]["hz"]),
            "frequency grid must strictly increase in integer Hz",
        )
        values = list(map(float, words[1:]))
        require(all(math.isfinite(x) for x in values), "non-finite network data")

        def db(x, y, header=header):
            if header[3] == "DB":
                return x
            mag = x if header[3] == "MA" else math.hypot(x, y)
            require(mag > 0, "zero magnitude cannot be graded in dB")
            return 20 * math.log10(mag)

        data.append(
            {
                "hz": int(h),
                "s21_db": db(*values[2:4]),
                "s21_degrees": math.degrees(math.atan2(values[3], values[2]))
                if header[3] == "RI"
                else values[3],
                "s12_db": db(*values[4:6]),
            }
        )
    require(data, "empty network")
    return data


def grade(row, b, guard):
    a, z = row["s21_db"], row["s12_db"]
    low = min(a, z) - guard
    high = max(a, z) + guard
    signed = max(b["minimum_db"] - high, low - b["maximum_db"])
    ok = low >= b["minimum_db"] and high <= b["maximum_db"]
    status = "pass" if ok else "fail" if signed > 0 else "uncertain"
    return dict(**row, **b, guard_db=guard, decision=status, clearance_db=signed)


def evaluate_network(rows, contract):
    g = number(contract["guard_db"], 0, 10)
    tests = {}
    for row in rows:
        f = row["hz"]
        bands = [b for b in contract["bands"] if b["lo"] <= f <= b["hi"]]
        require(len(bands) <= 1, "overlapping RF bands")
        if bands:
            tests[f] = grade(row, bands[0], g)
    require(
        tests
        and all(any(t["label"] == b["label"] for t in tests.values()) for b in contract["bands"]),
        "missing required RF band",
    )
    require(
        contract["legacy_hz"] and all(h in tests for h in contract["legacy_hz"]),
        "missing legacy measurements",
    )
    old = [tests[h] for h in contract["legacy_hz"]]
    decisive = [t for t in tests.values() if t["decision"] == "fail"]
    unclear = [t for t in tests.values() if t["decision"] == "uncertain"]
    status = (
        "legacy_blocked"
        if any(x["decision"] != "pass" for x in old)
        else "application_miss"
        if decisive
        else "unresolved"
        if unclear
        else "pass_at_samples"
    )
    # Equal one-setting marginal cost. Resolve ties by clearance.
    witness = (
        max(decisive, key=lambda x: (x["clearance_db"], -x["hz"]))
        if status == "application_miss"
        else None
    )
    return {
        "samples": len(rows),
        "tested": len(tests),
        "legacy": old,
        "status": status,
        "failing": len(decisive),
        "ambiguous": len(unclear),
        "witness": witness,
        "new_suite_hz": [*contract["legacy_hz"], *([witness["hz"]] if witness else [])],
    }


def archive(root):
    root = Path(root)
    sources = read(root / "sources.json")
    cases = read(root / "contracts.json")
    results = {}
    require({r["file"] for r in cases.values()} == set(sources), "archive mismatch")
    for key, info in cases.items():
        p = root / info["file"]
        require(
            hashlib.sha256(p.read_bytes()).hexdigest() == sources[p.name]["sha256"],
            "network file changed",
        )
        results[key] = evaluate_network(touchstone(p), info)
    return {
        "format": "nullbench-archive-rf/1",
        "evidence": "measured two-port, retrospective application masks",
        "independent_replications": 0,
        "cases": results,
    }
