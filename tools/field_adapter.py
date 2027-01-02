"""Exercise the two-tone CSV interface with all fifteen source histories, in memory."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_cold, field_impedance, field_monitor
from tools.field_source import ROOT


def decimal(value, digits):
    k = 10**digits
    return (
        ("-" if value < 0 else "") + str(abs(value) // k) + "." + str(abs(value) % k).zfill(digits)
    )


def signal_csv(cell, rows):
    header = ",".join(field_monitor.SIGNALS)
    lines = [header]
    for j, row in enumerate(rows):
        for i, hz in ((0, "10000"), (20, "31.6")):
            lines.append(f"{cell},{j},{hz}," + decimal(row[i + 33], 9))
    return ("\n".join(lines) + "\n").encode()


def capacity_csv(cell, visits, capacities):
    lines = [",".join(field_monitor.RESULTS)]
    lines.extend(f"{cell},{j},row{j}," + decimal(capacities[j], 3) for j in visits)
    return ("\n".join(lines) + "\n").encode()


def material(path):
    for task, source in (("pair", field_impedance.Spectra(path)), ("cold", field_cold.Cold(path))):
        d = read(ROOT / task / "discovery.json")
        v = read(ROOT / task / "verification.json")
        for item, check in zip(d["alerts"], v["results"], strict=True):
            unit = item["cell"]
            e = field_impedance.observations(source.get("EIS_" + unit + ".txt"))
            c = field_impedance.capacities(source.get("cap_" + unit + ".txt"))
            yield unit, e, c, item["predictions"]["fast"], check["grades"]["fast"]


def exercise(path):
    model = read(ROOT / "pair/pilot.json")["plans"]["fast"]
    results = []
    for cell, series, cap, forecast, truth in material(path):
        alert = field_monitor.proposal(signal_csv(cell, series), model)
        require(alert["signal"] == forecast, "different CSV alarm")
        if alert["state"] == "no-alert":
            require(truth["status"] == "no-alert", "missed CSV decision")
            results.append([cell, None, "quiet"])
            continue
        visits = alert["reference"] + alert["follow"]
        sample = capacity_csv(cell, visits, cap)
        entry = field_monitor.confirmation(alert, sample)
        require(
            (entry["verdict"] == "shortfall") == (truth["status"] == "confirmed")
            and entry["values_uah"] == truth["next_uah"],
            "CSV confirmation differs",
        )
        results.append([cell, forecast["at"], entry["verdict"]])
    require(len(results) == 15, "missing bench cases")
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    args = p.parse_args()
    results = exercise(args.from_dir)
    print("CSV agreement", len(results), digest(results))


if __name__ == "__main__":
    main()
