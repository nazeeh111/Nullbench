"""Grade physical archives separately from the synthetic design track."""

from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path
from statistics import median

from nullbench.adc import (
    CONTROL,
    HOLD,
    TRAIN,
    discover,
    probe,
    read_adc,
    replay_adc,
    shift,
)
from nullbench.model import read, require, save
from nullbench.rf import archive

ROOT = Path("bench/archives")


def cross(sweeps):
    rows = []
    for pair in combinations(TRAIN + HOLD, 2):
        p = discover([sweeps[n] for n in pair])

        def status(n, p=p):
            g = sweeps[n]["groups"]
            return probe(g, p["normalized_start"] + shift(g))["decision"]

        rows.append(
            dict(
                calibration=list(pair),
                normalized_start=p["normalized_start"],
                other_units={n: status(n) for n in TRAIN + HOLD if n not in pair},
                comparisons={n: status(n) for n in CONTROL},
            )
        )
    return rows


def incidents(adc):
    cards = read(ROOT / "incidents.json")
    e9 = cards["rp2350-e9"]
    bound = (
        e9["voltage_lower_v"]
        * 1e6
        / (e9["resistance_ohm"] * (1 + e9["resistance_fraction_allowance"]))
    )
    cc = cards["pi4-cc"]
    poe = cards["poe-hat"]
    old, new = poe["trip_ma"]
    u = poe["allowance_ma"]
    results = {
        "rp2040-e11": {
            "legacy": adc["legacy_pass"] == 10,
            "violation": adc["transfer_hits"] == 3,
            "control": adc["comparison_pass"] == 5,
            "transition_agreement": adc["observed_transition_codes"]
            == cards["rp2040-e11"]["transitions"],
        },
        "rp2350-e9": {
            "legacy": e9["baseline_low"] and e9["driven_high"],
            "violation": bound > e9["leakage_limit_ua"],
            "implied_current_lower_ua": bound,
        },
        "pi4-cc": {
            "legacy": all(v for _, v in cc["rows"][: cc["legacy_count"]]),
            "violation": any(not v for _, v in cc["rows"][cc["legacy_count"] :]),
        },
        "poe-hat": {
            "legacy": poe["nominal_ma"] < old - u,
            "violation": poe["load_ma"] > old + u,
            "control": new - u > poe["load_ma"],
        },
    }
    return {
        "format": "nullbench-incidents/1",
        "cases": results,
        "label": "retrospective cases with manufacturer documentation and external observations",
    }


def run(out):
    sweeps = read_adc(ROOT / "adc")
    a = replay_adc(sweeps)
    a["cross_validation"] = cross(sweeps)
    for name, raw in read(ROOT / "adc" / "witness-rows.json").items():
        record = a["records"][name]
        for obs in [*record["legacy"], record["added"]]:
            x, y = obs["duty"]
            delta = [
                median(raw[str(y)][k : k + 6]) - median(raw[str(x)][k : k + 6]) for k in (0, 6)
            ]
            require(delta == obs["delta"], "independent ADC median check")
    ir = incidents(a)
    rf = archive(ROOT / "rf")
    save(out / "adc.json", a)
    save(out / "incidents.json", ir)
    save(out / "rf.json", rf)
    print("ADC transfers", a["transfer_hits"], "comparisons", a["comparison_pass"])
    print("Historical", ir["cases"])
    print(
        "RF",
        [
            (n, r["status"], r["failing"], (r["witness"] or {}).get("hz"))
            for n, r in rf["cases"].items()
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("results"))
    run(p.parse_args().out)
