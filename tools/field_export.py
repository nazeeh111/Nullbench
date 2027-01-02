"""Check the same Ames experiments from a separate representation and readout.

Decimal time steps and rectangular current bounds follow the load instrument.
There is no dependency on the MATLAB parser, detector or trapezoid integrator.
"""

from __future__ import annotations

import argparse
import csv
import io
from collections import Counter, defaultdict
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_source import ROOT, Archive, publish, sha

TAG = "b8a97a692e36bf71398f577597ebffc3a29dd8bfd77ee2af6551f719c9c1bf77"
D = Decimal


class Export(Archive):
    def __init__(self, source=None):
        data = read("bench/field-export.json")
        require(digest(data) == TAG, "different CSV index")
        self.key = "alt"
        self.entries = data["files"]
        self.url = (
            "https://raw.githubusercontent.com/" + data["source"] + "/" + data["revision"] + "/"
        )
        self.path = Path(source) if source is not None else None
        self.prefix = {Path(n).name: n for n in self.entries}
        require(len(self.prefix) == len(self.entries) == 73, "wrong CSV comparison set")


def table(raw):
    return csv.DictReader(io.StringIO(raw.decode("ascii"), newline=""), strict=True)


def uah(area, high):
    return int(
        (area * D(1000000) / 3600).to_integral_value(
            rounding=ROUND_CEILING if high else ROUND_FLOOR
        )
    )


def rectangular(raw, amp, limit):
    """Bound the full intervals with outward rectangles at the load."""
    values = [
        (D(x["Time"]), D(x["Voltage_measured"]), abs(D(x["Current_load"]))) for x in table(raw)
    ]
    require(
        amp in (1, 2, 4)
        and values
        and values[0][0] == 0
        and all(x.is_finite() for r in values for x in r),
        "invalid export",
    )
    start = next((i for i, v in enumerate(values) if v[2] > D("0.5")), None)
    require(start is not None and 0 < start <= 8, "missing load")
    hi = lo = D(0)
    certain = True
    error = D("0.020")
    last_pass = 0
    for j in range(1, len(values)):
        t, v, b = values[j]
        prev, _, a = values[j - 1]
        dt = t - prev
        if not (
            0 < dt <= 45
            and D("0.5") <= v <= D("4.35")
            and (b < D("0.05") if j < start else abs(b - amp) <= D("0.085"))
        ):
            return dict(verdict="open", reason="profile", sample=j)
        # First step is assigned a lower limit of zero. Upper bound
        # gives every interval to its larger endpoint plus the allowance.
        hi += dt * (max(a, b) + error)
        if j > start:
            lo += dt * max(D(0), min(a, b) - error)
        certain = certain and v > D("2.705")
        if certain:
            last_pass = uah(lo * D("0.9995"), False)
        upper = uah(hi * D("1.0005"), True)
        result = dict(sample=j, safe_lower_uah=last_pass, upper_uah=upper)
        if last_pass >= limit * 1000:
            return dict(verdict="pass", **result)
        if v < D("2.695"):
            return dict(verdict="fail" if upper < limit * 1000 else "open", **result)
    return dict(verdict="open", reason="short")


def assignments(grade, mask):
    """Use the earliest confirmed transition if available, otherwise the earliest failure."""
    jobs = {}
    confirmed = {}
    for item in grade["records"]:
        unit = item["cell"]
        blocks = [
            (l, b)
            for l in item["lanes"]
            for b in l["blocks"]
            if b["adjudicated"] and b["repeat"][0] == "fail"
        ]
        for lane, b in blocks:
            for x in b["detail"]:
                confirmed[unit, x["sequence"]] = x["check"]["source_uah"]
        if not blocks:
            continue
        group, anchor = min(blocks, key=lambda v: (v[1]["baseline"] is None, v[1]["first"]))
        for x in anchor["detail"]:
            jobs[unit, x["sequence"]] = (group["ambient_c"], group["nominal_a"], "fail")
        if anchor["baseline"]:
            slots = mask[unit]
            i = slots.index(anchor["baseline"])
            # The export catalog contains exactly the reference block and
            # selected failure block. Nonconsecutive sequence numbers are valid.
            for j in slots[i : i + 3]:
                require(j < anchor["first"], "misplaced control")
                jobs[unit, j] = (group["ambient_c"], group["nominal_a"], "pass")
    return jobs, confirmed


def audit(source, grade, search):
    library = source.get("metadata.csv")
    meta = defaultdict(list)
    index = defaultdict(list)
    for r in table(library):
        if r["type"] != "discharge":
            continue
        cell = r["battery_id"]
        meta[cell].append(r)
        if r["filename"] in source.prefix:
            index[cell].append(len(meta[cell]))
    jobs, confirmed = assignments(grade, index)
    limits = {item["cell"]: item["required_mah"] for item in search["records"]}
    for item in search["records"]:
        require(
            sum(t["cycles"] for t in item["lanes"]) == len(meta[item["cell"]]),
            "different archive length",
        )
    copied = 0
    for (unit, j), expected in confirmed.items():
        capacity = meta[unit][j - 1]["Capacity"]
        copied += int(round(D(capacity) * 1000000) == expected)
    items = sorted(jobs)
    filenames = [meta[u][j - 1]["filename"] for u, j in items]
    require(
        set(filenames) == set(source.prefix) - {"metadata.csv"} and len(filenames) == 72,
        "incomplete controls",
    )
    results = []
    for (unit, j), (name, raw) in zip(items, source.stream(filenames), strict=True):
        c, a, target = jobs[unit, j]
        d = meta[unit][j - 1]
        require(name == d["filename"] and int(d["ambient_temperature"]) == c, "misplaced signal")
        grade2 = rectangular(raw, a, limits[unit])
        reference = round(D(d["Capacity"]) * 1000000)
        results.append(
            dict(
                cell=unit,
                sequence=j,
                file=sha(raw),
                expected=target,
                source_uah=reference,
                **grade2,
            )
        )
    count = Counter(x["expected"] + "_" + x["verdict"] for x in results)
    return dict(
        metadata=sha(library),
        capacity_checks=len(confirmed),
        capacity_matches=copied,
        recalculated=dict(count),
        records=results,
    )


def run(root, path, check=False):
    v = read(ROOT / "cell/verification.json")
    d = read(ROOT / "cell/discovery.json")
    require(v["discovery"] == digest(d), "invalid reference")
    data = dict(
        format="nullbench-field-export/1",
        verification=digest(v),
        catalog=TAG,
        **audit(Export(path), v, d),
    )
    publish(root / "cell/export.json", data, check)
    print(digest(data), data["capacity_matches"], data["recalculated"])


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
