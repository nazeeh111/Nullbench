"""Pin and reduce the sine-wave scope acquisitions in the DAFx 2025 archive.

The importer reads only explicit oscilloscope CSVs. It never executes code,
imports a notebook or retrieves other kinds of media from the project.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from nullbench.model import read, require, solve
from nullbench.storage import put_once

REV = "36c9cf56381c86d862fab640ee6b6005cb965863"
BASE = "https://raw.githubusercontent.com/frantic0/dafx25/" + REV + "/"
PATH = re.compile(
    r"(?:real|synth)-diodes-(?:[124]f-1r-)?(?:out|in-T(?:00|10)-L10-D00)/(?:100Hz|1kHz)-[12]V/scope\.csv"
)


def inputs():
    lock = read("bench/diode-lock.json")
    require(lock["revision"] == REV and len(lock["files"]) == 48, "unexpected archive")
    require(
        lock["protocol_sha256"]
        == hashlib.sha256(Path("docs/NONLINEAR.md").read_bytes()).hexdigest(),
        "protocol changed",
    )
    for k, meta in lock["files"].items():
        require(
            PATH.fullmatch(k)
            and 0 < meta["size"] < 2_000_000
            and re.fullmatch("[0-9a-f]{40}", meta["blob"]),
            "unexpected archive path or size",
        )
    return lock["files"]


def blob_id(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest()


def confirm(raw, expected):
    require(
        len(raw) == expected["size"] and blob_id(raw) == expected["blob"],
        "archived scope digest differs",
    )
    return raw


def fetch(root, *, spectra=False):
    if spectra:
        from tools.spectrum import inputs as spectrum_inputs

        catalog = spectrum_inputs()
    else:
        catalog = inputs()

    def one(name):
        path = root / name
        meta = catalog[name]
        if path.exists():
            confirm(path.read_bytes(), meta)
            return
        for attempt in range(3):
            try:
                with urllib.request.urlopen(BASE + name, timeout=60) as response:
                    body = response.read(meta["size"] + 1)
                break
            except OSError:
                if attempt >= 2:
                    raise
                time.sleep(attempt + 1)
        put_once(path, confirm(body, meta))
        confirm(path.read_bytes(), meta)

    with ThreadPoolExecutor(max_workers=3) as pool:
        for i, _ in enumerate(pool.map(one, catalog), 1):
            if not i % 6:
                print(
                    "Verified spectrum files" if spectra else "Verified scope files", i, flush=True
                )


def estimate(time_axis, y, f, begin, end):
    """Fit DC + seven harmonic pairs to original sample times by least squares."""
    from bisect import bisect_left

    first, last = bisect_left(time_axis, begin), bisect_left(time_axis, end)
    t = [(q - begin) * f * math.tau for q in time_axis[first:last]]
    y = y[first:last]
    cols = [[1.0] * len(y)]
    for n in range(1, 8):
        cols.extend([[math.cos(n * q) for q in t], [math.sin(n * q) for q in t]])

    def dot(a, b):
        return math.fsum(x * z for x, z in zip(a, b))

    gram = [[0.0] * 15 for _ in cols]
    for i in range(len(cols)):
        for j in range(i + 1):
            gram[i][j] = gram[j][i] = dot(cols[i], cols[j])
    fitted = solve(gram, [dot(c, y) for c in cols])
    return [math.hypot(fitted[2 * n - 1], fitted[2 * n]) for n in range(1, 8)]


def quadrature(time_axis, y, f, start):
    """Independent direct sum after resampling five periods to a phase grid."""
    from bisect import bisect_right

    N = 256 * 5
    projected = []
    for n in range(N):
        t = start + n / (256 * f)
        idx = bisect_right(time_axis, t) - 1
        require(0 <= idx < len(y) - 1, "bad resample range")
        h = (t - time_axis[idx]) / (time_axis[idx + 1] - time_axis[idx])
        projected.append(y[idx] + h * (y[idx + 1] - y[idx]))
    amps = []
    for h in range(1, 8):
        omega = math.tau * h / 256
        re = sum(v * math.cos(i * omega) for i, v in enumerate(projected))
        im = sum(v * math.sin(i * omega) for i, v in enumerate(projected))
        amps.append(2 * math.sqrt(re**2 + im**2) / N)
    return amps


def measurements(time_axis, values, f):
    span = 5 / f
    require(time_axis[-1] - time_axis[0] >= 2 * span, "fewer than ten periods")
    ans = []
    for t0 in (time_axis[0], time_axis[-1] - span):
        a = estimate(time_axis, values, f, t0, t0 + span)
        b = quadrature(time_axis, values, f, t0)
        require(min(a[0], b[0]) > 0.005, "weak fundamental")
        require(abs(a[0] - b[0]) <= 0.02 * a[0], "fundamental disagreement")
        require(
            all(abs(x / a[0] - y / b[0]) <= 0.01 for x, y in zip(a, b)), "harmonic disagreement"
        )
        ans.append(dict(fit=[round(x, 10) for x in a], integral=[round(x, 10) for x in b]))
    return ans


def parse(raw, path):
    label = path.split("/")[1]
    f = 100 if label.startswith("100Hz") else 1000
    drive = int(label[-2])
    head = {}
    contents = []
    for line in raw.decode("utf-8-sig").splitlines():
        if line.startswith("#"):
            k, _, v = line[1:].partition(":")
            require(k not in head, "duplicate instrument field")
            head[k] = v.strip()
        elif line.strip():
            contents.append(line)
    require(head["Device Name"] == "Discovery3" and head["Type"] == "Sine", "unexpected source")
    require(
        head["Offset"] == "0 V"
        and head["Frequency"] == ("100 Hz" if f == 100 else "1 kHz")
        and head["Amplitude"] == f"{drive} V",
        "command header disagrees with file condition",
    )
    require(
        re.fullmatch(
            r"Range: (200|500) mV/div Offset: 0 V Sample Mode: Average", head["Channel 1"]
        ),
        "unreviewed channel setting",
    )
    reported = float(head["Sample rate"].removesuffix("Hz"))
    table = csv.reader(contents)
    require(next(table) == ["Time (s)", "Channel 1 (V)"], "expected time and single output")
    time_axis = []
    values = []
    for row in table:
        require(len(row) == 2, "ragged waveform")
        t, v = map(float, row)
        require(math.isfinite(t) and math.isfinite(v), "nonfinite samples")
        time_axis.append(t)
        values.append(v)
    require(len(values) == int(head["Samples"]) == 32768, "incomplete scope record")
    require(all(b > a for a, b in zip(time_axis, time_axis[1:])), "nonmonotone time")
    dt = (time_axis[-1] - time_axis[0]) / (len(values) - 1)
    require(
        abs(dt * reported - 1) < 1e-5
        and max(abs((b - a) / dt - 1) for a, b in zip(time_axis, time_axis[1:])) < 1e-4,
        "nonuniform or unexpected sample timing",
    )
    require(dt * f <= 1 / 32, "undersampled")
    require(max(map(abs, values)) < 2.5, "outside low range")
    import struct

    signal = hashlib.sha256(struct.pack("<32768d", *values)).hexdigest()
    return (
        dict(
            frequency_hz=f,
            drive_vpk=drive,
            duration_ms=round((time_axis[-1] - time_axis[0]) * 1000, 7),
            rate_hz=reported,
            sample_count=len(values),
            signal_id=signal,
        ),
        time_axis,
        values,
    )


def reduce_all(root):
    from collections import defaultdict

    groups = defaultdict(list)
    records = {}
    for k, expected in inputs().items():
        body = confirm((root / k).read_bytes(), expected)
        sha = hashlib.sha256(body).hexdigest()
        row = {"sha256": sha}
        groups["raw", sha].append(k)
        try:
            meta, t, y = parse(body, k)
            row.update(meta)
            groups["samples", meta["signal_id"]].append(k)
            row["windows"] = measurements(t, y, meta["frequency_hz"])
            row["status"] = "valid"
        except (ValueError, KeyError, ArithmeticError) as e:
            row.update(status="quarantine", reason=str(e))
        records[k] = row
        print(k, row["status"], row.get("reason", ""), flush=True)
    conflicted = {tuple(sorted(v)) for v in groups.values() if len(v) > 1}
    for g in conflicted:
        for k in g:
            records[k].pop("windows", None)
            records[k].update(status="quarantine", reason="same acquisition under different labels")
    return dict(
        format="nullbench-scope-harmonics/1",
        source_revision=REV,
        collisions=[list(g) for g in sorted(conflicted)],
        records=records,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, default=Path(".work/diodes/raw"))
    p.add_argument("--download", action="store_true")
    p.add_argument("--out", type=Path, default=Path("build/diode-reductions.json"))
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    if a.download:
        fetch(a.raw)
    reduction = reduce_all(a.raw)
    payload = json.dumps(reduction, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if not a.check:
        put_once(a.out, payload.encode())
    require(read(a.out) == reduction, "published harmonic estimates differ")
    print(len(reduction["collisions"]), "sets of duplicate records")


if __name__ == "__main__":
    main()
