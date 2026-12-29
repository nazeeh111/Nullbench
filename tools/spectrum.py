"""Second acquisition mode from the same hardware study. No device access."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import struct
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from nullbench.model import digest, read, require
from nullbench.nonlinear import (
    BASE,
    CONDITIONS,
    LIMITS,
    expected_names,
    filename,
)
from nullbench.storage import put_once
from tools.diode_data import REV, confirm, fetch
from tools.diode_data import inputs as scope_catalog

OBS = Path("bench/archives/diodes/spectra.json")
REPORT = Path("output/spectrum.json")


def inputs():
    obj = read("bench/spectrum-lock.json")
    require(
        obj["revision"] == REV
        and obj["protocol_sha256"]
        == hashlib.sha256(Path("docs/SPECTRUM.md").read_bytes()).hexdigest(),
        "spectrum protocol differs",
    )
    require(obj["waveform_result"] == digest(read("output/diodes.json")), "scope study changed")
    expected = {k.replace("/scope.csv", "/spectrum.csv") for k in expected_names()}
    require(
        set(obj["files"]) == expected
        and all(0 < v["size"] < 1_000_000 for v in obj["files"].values()),
        "unregistered measurement",
    )
    return obj["files"]


def calibrate(values, f, neighbors):
    """Relative amplitudes from a common window and adjacent power bins."""
    amplitudes = []
    for h in range(1, 8):
        c = round(f * h * 16384 / 40000)
        lo, hi = c - neighbors, c + neighbors
        require(0 <= lo <= hi < len(values), "unavailable bins")
        amp = math.sqrt(math.fsum(10 ** (dbv / 10) for dbv in values[lo : hi + 1]))
        require(math.isfinite(amp) and amp > 0, "bad voltage")
        amplitudes.append(round(amp, 11))
    return amplitudes


def stamp(raw):
    head = raw.decode("utf-8-sig").splitlines()[:10]
    serial = next(s for s in head if s.startswith("#Serial Number:"))
    clock = next(s for s in head if s.startswith("#Date Time: ")).split(": ", 1)[1]
    return serial, datetime.strptime(clock[:23], "%Y-%m-%d %H:%M:%S.%f")


def parse(key, raw, scope):
    serial, time = stamp(raw)
    other, earlier = stamp(scope)
    elapsed = round((time - earlier).total_seconds() * 1000)
    require(abs(elapsed) >= 1000, "concurrent timestamps")
    condition = key.split("/")[1]
    f = 100 if condition.startswith("100Hz") else 1000
    drive = int(condition[-2])
    lines = raw.decode("utf-8-sig").splitlines()
    required = [
        "#Digilent WaveForms Spectrum Analyzer",
        "#Device Name: Discovery3",
        "#Trace: Trace 1",
        "#Start: 0 Hz",
        "#Stop: 20000 Hz",
        "#BINs: 8193",
        "#Rate: 40000 Hz",
        "#Samples: 16384",
        "#Window: Blackman-Harris",
        "#Frequency: " + ("100 Hz" if f == 100 else "1 kHz"),
        "#Type: Sine",
        "#Offset: 0 V",
        f"#Amplitude: {drive} V",
        "#Wavegen Channel 1: Running",
    ]
    require(
        all(lines[:45].count(x) == 1 for x in required)
        and lines[lines.index("#Samples: 16384") + 1] == "#Channel: C1",
        "spectrum header mismatch",
    )
    values = []
    start = lines.index("Frequency (Hz),Trace 1 (dBV),Phase (deg)") + 1
    for i, row in enumerate(csv.reader(lines[start:])):
        require(len(row) == 3, "ragged spectrum")
        hz, dbv, phase = map(float, row)
        require(
            hz == i * 40000 / 16384 and math.isfinite(dbv) and math.isfinite(phase), "invalid trace"
        )
        values.append(dbv)
    require(len(values) == 8193, "incomplete spectrum")
    grid_hash = hashlib.sha256(struct.pack("<8193d", *values)).hexdigest()
    return dict(
        status="valid",
        frequency_hz=f,
        drive_vpk=drive,
        same_instrument=serial == other,
        delay_ms=elapsed,
        grid_id=grid_hash,
        narrow=calibrate(values, f, 4),
        wide=calibrate(values, f, 6),
    )


def reduce_all(root):
    table = {}
    both = defaultdict(list)
    waves = scope_catalog()
    for k, item in sorted(inputs().items()):
        scope = k.replace("/spectrum.csv", "/scope.csv")
        raw = confirm((root / k).read_bytes(), item)
        original = confirm((root / scope).read_bytes(), waves[scope])
        row = {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "scope_sha256": hashlib.sha256(original).hexdigest(),
        }
        both["file", row["sha256"]].append(k)
        try:
            row.update(parse(k, raw, original))
            both["spectrum", row["grid_id"]].append(k)
        except (ValueError, IndexError, KeyError, ArithmeticError, StopIteration) as e:
            row.update(status="quarantine", reason=str(e))
        table[k] = row
    duplicates = {tuple(sorted(items)) for items in both.values() if len(items) > 1}
    for group in duplicates:
        for name in group:
            for field in ("narrow", "wide"):
                table[name].pop(field, None)
            table[name].update(status="quarantine", reason="same spectrum under different labels")
    return dict(
        format="nullbench-spectrum-reductions/1",
        revision=REV,
        records=table,
        collisions=sorted(map(list, duplicates)),
    )


def spectral_grade(a, b):
    levels, shapes = [], []
    for mode in ("narrow", "wide"):
        x, y = a[mode], b[mode]
        levels.append(20 * math.log10(y[0] / x[0]))
        shapes.append(math.dist([u / x[0] for u in x[1:]], [v / y[0] for v in y[1:]]))

    def verdict(values, minimum, maximum, guard):
        if all(v - guard > maximum for v in values):
            return "high"
        if all(v + guard < minimum for v in values):
            return "low"
        if all(minimum + guard <= v <= maximum - guard for v in values):
            return "pass"
        return "uncertain"

    return dict(
        level=verdict(levels, -LIMITS["level_db"], LIMITS["level_db"], LIMITS["level_guard_db"]),
        shape=verdict(shapes, -math.inf, LIMITS["shape"], LIMITS["shape_guard"]),
        level_db=list(map(lambda v: round(v, 8), levels)),
        shape_distance=list(map(lambda v: round(v, 8), shapes)),
    )


def replay(observations):
    records = observations["records"]
    raw = read("bench/archives/diodes/reductions.json")["records"]
    study = read("output/diodes.json")
    require(
        set(records) == set(inputs())
        and observations["revision"] == REV
        and observations["format"] == "nullbench-spectrum-reductions/1",
        "spectrum inputs differ",
    )
    groups = defaultdict(list)
    for k, r in records.items():
        ref = raw[k.replace("/spectrum.csv", "/scope.csv")]
        require(ref["sha256"] == r["scope_sha256"], "different scope reduction")
        groups["source", r["sha256"]].append(k)
        if "grid_id" in r:
            groups["trace", r["grid_id"]].append(k)
        if r["status"] == "valid":
            require(
                "grid_id" in r
                and abs(r["delay_ms"]) >= 1000
                and r["frequency_hz"] == ref["frequency_hz"]
                and r["drive_vpk"] == ref["drive_vpk"],
                "unpaired stimulus",
            )
            for mode in ("narrow", "wide"):
                require(
                    len(r[mode]) == 7
                    and all(type(v) in (float, int) and 0 < v < 10 for v in r[mode]),
                    "invalid spectral data",
                )
        else:
            require(
                r["status"] == "quarantine"
                and "reason" in r
                and "wide" not in r
                and "narrow" not in r,
                "invalid quarantine",
            )
    duplicates = sorted({tuple(sorted(v)) for v in groups.values() if len(v) > 1})
    require(
        list(map(list, duplicates)) == observations["collisions"]
        and all(records[k]["status"] == "quarantine" for g in duplicates for k in g),
        "duplicate not quarantined",
    )
    paired = {}
    for key, entry in study["cases"].items():
        fixture, setting = key.split("/")
        mat = {}
        for condition in CONDITIONS:

            def row(preset):
                name = filename(fixture, preset, condition)
                return records[name.replace("/scope.csv", "/spectrum.csv")]

            x, y = row("real"), row(setting)
            if (
                x["status"] != "valid"
                or y["status"] != "valid"
                or entry["conditions"][condition]["decision"] == "unavailable"
            ):
                mat[condition] = {"available": False}
            else:
                mat[condition] = dict(available=True, **spectral_grade(x, y))
        verdict = "not_a_scope_miss"
        if entry["status"] == "application_miss":
            t = entry["witness"]
            old = entry["conditions"][t]
            new = mat[t]
            if not new["available"] or not mat[BASE]["available"]:
                verdict = "unavailable"
            elif mat[BASE]["level"] != "pass":
                verdict = "original_not_confirmed"
            elif study["controls"][fixture][t]["decision"] != "pass":
                verdict = "control_not_confirmed"
            elif any(
                old[metric] in ("high", "low") and new[metric] == old[metric]
                for metric in ("level", "shape")
            ):
                verdict = "supported"
            else:
                verdict = "not_supported"
        paired[key] = dict(scope=entry["status"], result=verdict, settings=mat)

    def counts(regular):
        return dict(
            Counter(
                q["result"]
                for name, q in paired.items()
                if name.endswith("1f-1r") == regular and q["result"] != "not_a_scope_miss"
            )
        )

    return dict(
        format="nullbench-spectrum-study/1",
        source=digest(observations),
        scope=digest(study),
        regular=counts(True),
        altered=counts(False),
        cases=paired,
        captures=dict(Counter(r["status"] for r in records.values())),
        distinct_files=len(set(r["sha256"] for r in records.values())),
        paired_instrument_matches=sum(r.get("same_instrument", False) for r in records.values()),
        independence="separate instrument modes and timestamps from one published study, no independent laboratory receipt",
    )


def write(path, data):
    put_once(path, (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode())
    require(read(path) == data, "saved spectrum reduction differs")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, default=Path(".work/diodes/raw"))
    p.add_argument("--download", action="store_true")
    p.add_argument("--reduce", action="store_true")
    p.add_argument("--source", type=Path, default=OBS)
    p.add_argument("--out", type=Path, default=REPORT)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    if a.download:
        fetch(a.raw)
        fetch(a.raw, spectra=True)
    if a.reduce:
        write(a.source, reduce_all(a.raw))
    result = replay(read(a.source))
    if not a.check:
        write(a.out, result)
    require(digest(result) == digest(read(a.out)), "prior spectrum report changed")
    print(result["captures"], "matched", result["regular"], "altered", result["altered"])
    print(result["cases"]["in-T10-L10-D00/1f-1r"]["settings"][BASE])


if __name__ == "__main__":
    main()
