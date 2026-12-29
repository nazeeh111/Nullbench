"""Independent verifier for a code-width decision. Start from original files.

This path uses no project import. It reads raw CSV and unrounded numbers,
uses convolution, and compares floating point ratios to the released
rational values. NumPy is optional for users of the main replay.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from decimal import Decimal
from pathlib import Path


def insist(cond, detail):
    if not cond:
        raise ValueError(detail)


def audit(raw, source, root, out=None):
    import numpy as np

    manifest = json.loads(Path("bench/archives/adc/manifest.json").read_bytes())["captures"]
    protocol = json.loads(Path("bench/width-lock.json").read_bytes())
    ramps = {}
    for k, meta in sorted(manifest.items()):
        blob = (raw / (k + ".csv")).read_bytes()
        insist(hashlib.sha256(blob).hexdigest() == meta["raw_sha256"], "raw ramp changed")
        rows = np.loadtxt(io.BytesIO(blob), delimiter=",", dtype=np.int64)
        insist(
            rows.shape == (32768, 13) and np.array_equal(rows[:, 0], np.arange(32768)),
            "invalid ramp",
        )
        readings = rows[:, 1:]
        insist(np.min(readings) >= 0 and np.max(readings) <= 4095, "outside 12 bits")
        ramps[k] = [
            np.bincount(x.flatten(), minlength=4096)
            for x in (readings, readings[:, :6], readings[:, 6:])
        ]
    insist(
        sorted(ramps) == [f"rp{chip}adc{i}" for chip in (2040, 2350) for i in range(1, 6)],
        "missing units",
    )

    def intervals(data):
        total = np.convolve(data, np.ones(128), mode="valid")[:3968]
        center = data[64:4032].astype(float)
        insist(np.all(total > 0) and len(center) == len(total), "wrong window")
        out = []
        for g in [-0.1, 0.0, 0.1]:
            out.append(128.0 * (1 + g) * center / ((1.0 - g) * total + 2 * g * center))
        return np.array(out)

    # Choose without reading the published suite or the comparison vector.
    idx = np.array([256, 1024, 2048, 3072, 3840]) - 64
    scores = np.minimum(intervals(ramps["rp2040adc1"][0])[0], intervals(ramps["rp2040adc2"][0])[0])
    scores[idx] = 0
    positions = np.flatnonzero(scores > 4)
    ranking = sorted(positions, key=lambda i: (-scores[i], i))
    chosen = int(ranking[0]) + 64
    supplied = json.loads((root / "suite.json").read_bytes())
    insist(
        [int(i) + 64 for i in ranking] == [r["code"] for r in supplied["qualifying"]]
        and supplied["additional"] == [chosen]
        and (idx + 64).tolist() == supplied["installed"],
        "different search",
    )
    raw_width = source.read_text().split()
    integers = [str(round(Decimal(n) * 10**9)) for n in raw_width]
    insist(
        len(raw_width) == 4095
        and hashlib.sha256(("\n".join(integers) + "\n").encode()).hexdigest() == protocol["sine"],
        "wrong sine vector",
    )
    widths = np.array(raw_width, dtype=float) + 1
    insist(np.all(widths >= 0), "negative width")
    ref = json.loads((root / "summary.json").read_bytes())
    maximum = 0.0

    def confirm(values, record):
        nonlocal maximum
        true = intervals(values)
        decisions = np.where(true[2] <= 4, "pass", np.where(true[0] > 4, "fail", "uncertain"))
        insist(
            all(decisions[idx] == "pass") and record["before"] == "pass", "changed original grade"
        )
        insist(decisions[chosen - 64] == record["after"], "changed final decision")
        for i in [*idx, chosen - 64]:
            row = record["decisions"][str(int(i) + 64)]
            for n, field in enumerate(("lower", "ratio", "upper")):
                delta = abs(float(true[n, i]) - row[field])
                insist(delta < 7e-9, "different ratio")
                maximum = max(delta, maximum)
            insist(decisions[i] == row["verdict"], "changed individual decision")
        return record["after"]

    outcomes = {}
    for k, arrays in ramps.items():
        reference = ref["devices"][k]
        outcomes[k] = [
            confirm(a, row)
            for a, row in zip(arrays, [reference["whole"], *reference["halves"]], strict=True)
        ]
    observed = confirm(widths, ref["independent"])
    result = dict(
        format="nullbench-width-audit/1",
        selected=chosen,
        article=observed,
        maximum_error_limit=7e-9,
        ratios_checked=31 * 6 * 3,
        code_checks=31 * 6,
        conversions=len(ramps) * 32768 * 12,
        outcomes=outcomes,
        selection_candidates=len(scores) - len(idx),
        report_sha256=hashlib.sha256((root / "summary.json").read_bytes()).hexdigest(),
    )
    if out:
        if out.exists():
            insist(json.loads(out.read_bytes()) == result, "different earlier receipt")
        else:
            with out.open("x") as stream:
                stream.write(json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n")
    print(
        "Verified",
        chosen,
        observed,
        result["ratios_checked"],
        "ratios. Largest absolute difference",
        maximum,
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, required=True)
    p.add_argument("--listing", type=Path, required=True)
    p.add_argument("--root", type=Path, default=Path("output/width"))
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    audit(a.raw, a.listing, a.root, a.out)
