"""Sensitivity to the last active charger sample. Exploratory, after the full study.

An apparent threshold crossing is not a claim about the charger's internal
stop bit. The two current channels need not have the same reference point.
"""

from __future__ import annotations

import argparse
import math
from collections import Counter
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_mat import parse
from tools.field_source import ROOT, Archive, publish, sha


def last(data):
    output = next((k for k in ("Voltage_charge", "Voltage_load") if k in data), None)
    supply = next((k for k in ("Current_charge", "Current_load") if k in data), None)
    if output is None or supply is None:
        return None
    ts, v, i, source_v, source_i = [
        data[k].vector() for k in ("Time", "Voltage_measured", "Current_measured", output, supply)
    ]
    if not len(ts) == len(v) == len(i) == len(source_v) == len(source_i):
        return None
    j = next(
        (
            k
            for k in reversed(range(len(ts)))
            if 4.1 <= source_v[k] <= 5.0 and 0.005 < abs(source_i[k]) <= 2
        ),
        None,
    )
    if j is None or not all(math.isfinite(x) for x in (v[j], i[j], max(v), ts[j])):
        return None
    peak = max(v)
    ready = (
        ts[j] >= 600
        and 4.18 <= v[j] <= 4.22
        and 4.2 <= peak <= 4.35
        and sum(1.45 <= x <= 1.55 for x in i[:j]) >= 10
    )
    battery = ready and 0 < i[j] <= 0.02
    supply_ok = ready and abs(source_i[j]) <= 0.02
    return dict(
        typical_profile=ready,
        battery=battery,
        charger=supply_ok,
        pair=battery and supply_ok,
        terminal_battery_ua=round(i[j] * 1e6),
        terminal_charger_ua=round(abs(source_i[j]) * 1e6),
        terminal_uv=round(v[j] * 1e6),
        peak_uv=round(peak * 1e6),
    )


def prior(blob, unit):
    pending = None
    result = {}
    for event in parse(blob, unit)["cycle"].data:
        op = event["type"].data.strip()
        if op == "charge":
            pending = last(event["data"].one())
        elif op == "discharge":
            result[len(result) + 1] = pending
            pending = None
    return result


def evaluate(path):
    ref = read(ROOT / "cell/verification.json")
    original = read(ROOT / "cell/discovery.json")
    require(ref["discovery"] == digest(original), "different cohort")
    src = Archive("nasa", path)
    groups = []
    counts = Counter()
    for assigned, item in zip(original["records"], ref["records"], strict=True):
        name = item["cell"]
        raw = src.get(name + ".mat")
        require(sha(raw) == assigned["source"] and assigned["cell"] == name, "changed measurements")
        results = prior(raw, name)
        units = Counter()
        seen = set()
        full = []
        for lane in item["lanes"]:
            for block in lane["blocks"]:
                if not block["adjudicated"] or block["repeat"][0] != "fail":
                    continue
                counts["blocks"] += 1
                observations = [results[y["sequence"]] for y in block["detail"]]
                row = dict(
                    first=block["first"],
                    prior_capacity_pass=block["baseline"] is not None,
                    nominal_a=lane["nominal_a"],
                    ambient_c=lane["ambient_c"],
                )
                for key in ("typical_profile", "battery", "charger", "pair"):
                    checks = sum(bool(x and x[key]) for x in observations)
                    row[key] = checks
                    counts[key + "_records"] += checks
                    if checks == 3:
                        counts[key + "_blocks"] += 1
                        units[key] += 1
                        seen.add(key)
                        if row["prior_capacity_pass"]:
                            counts[key + "_after_pass_blocks"] += 1
                            seen.add(key + "_after_pass")
                if all(observations):
                    row["max_cell_ua"] = max(v["terminal_battery_ua"] for v in observations)
                    row["max_supply_ua"] = max(v["terminal_charger_ua"] for v in observations)
                if name == "B0006" and block["first"] in (127, 166):
                    row["end_readings"] = observations
                full.append(row)
        for key in sorted(seen):
            counts[key + "_cells"] += 1
        groups.append(
            dict(
                cell=name,
                blocks=full,
                all_three={k: units[k] for k in ("typical_profile", "battery", "charger", "pair")},
            )
        )
    return dict(
        format="nullbench-field-endpoint/1",
        reference=digest(ref),
        summary=dict(counts),
        cohort=groups,
    )


def run(folder, path, check=False):
    data = evaluate(path)
    publish(folder / "cell/endpoint.json", data, check)
    print(digest(data), data["summary"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--from-dir", type=Path)
    group.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    run(args.root, args.from_dir, args.check)


if __name__ == "__main__":
    main()
