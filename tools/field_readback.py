"""Cross-check every possible five-word window on the recorded return lanes.

Use a locally compiled tests/field-gate.cpp. The C++ engine compares each
window under all five erasure choices to its entire lane capture. This
adds the seven end windows excluded by the twelve-word design search.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import subprocess
from collections import Counter
from pathlib import Path

from nullbench.model import decode, digest, read, require
from tools import field_gate
from tools.field_source import ROOT, publish, sha
from tools.field_timing import BUNDLE, FULL, SIZE, SMALL, Bench, members, scans


def packet(lanes):
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(field_gate.COLUMNS)
    for j in field_gate.OFFSETS:
        w.writerow([j] + [lanes[k][j] for k in range(8, 16)])
    return f.getvalue().encode()


def one(engine, files, n):
    unique = set()
    signal = set()
    trial = None
    slab = bytearray()
    for ch, d, raw in scans(files, n):
        sig = sha(raw)
        require(sig not in unique, "duplicate captured input")
        unique.add(sig)
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            data = stream.read(3_000_001)
        require(len(data) <= 3_000_000, "capture too large")
        capture = decode(data)
        lanes = {v["logical"]: bytes(v["words"]) for v in capture["channels"]}
        require(
            len(capture["channels"]) == len(lanes) == 8
            and set(lanes) == set(range(8, 16))
            and all(len(s) == SIZE for s in lanes.values()),
            "missing lane",
        )
        if (ch, d) == (12, 0):
            trial = packet(lanes)
        all_lanes = b"".join(lanes[k] for k in range(8, 16))
        signal.add(sha(all_lanes))
        slab.extend(all_lanes)
    result = subprocess.run(
        [str(engine.resolve(strict=True)), "captures"],
        input=slab,
        check=True,
        capture_output=True,
        timeout=180,
    )
    rows = result.stdout.splitlines()
    require(trial is not None and len(rows) == 4 * n * 8, "native row count")
    counts = Counter()
    lowest = 32
    misses = fragile = 0
    for i, row in enumerate(rows):
        tag, minimum, miss, risk = map(int, row.split())
        require(
            0 <= tag <= 2 and 0 <= minimum <= 24 and 0 <= miss <= 4091 and 0 <= risk <= 4091,
            "invalid native certificate",
        )
        counts[str(8 + i % 8), ["low", "high", "switching"][tag]] += 1
        if tag == 2:
            lowest = min(lowest, minimum)
        misses += miss
        fragile += risk
    return (
        dict(
            starts=len(rows) * (SIZE - 4),
            min_distance=lowest,
            unresolved=misses,
            insufficient_distance=fragile,
            booked=field_gate.evaluate(trial)["returns"],
            census={
                str(k): {t: counts[str(k), t] for t in ("low", "high", "switching")}
                for k in range(8, 16)
            },
        ),
        signal,
        trial,
    )


def verify(engine, path):
    tests = subprocess.check_output([str(engine.resolve(strict=True))], timeout=30).decode().strip()
    require(tests == "370 live strings, 47616 single flips, 216 ordered triples", "native envelope")
    before = members(Bench("before", path).get(BUNDLE))
    after = members(Bench("after", path).get(BUNDLE))
    first, seen, a = one(engine, before, FULL)
    again, extra, b = one(engine, before, SMALL)
    repaired, last, c = one(engine, after, FULL)
    return dict(
        format="nullbench-return-native/1",
        engine=tests,
        sources={
            k: sha(Path(k).read_bytes())
            for k in ("tests/field-gate.cpp", "instruments/field_gate.cpp", "tools/field_gate.py")
        },
        packets=4 * (2 * FULL + SMALL),
        distinct_signals=len(seen | extra | last),
        signals_per_scan=[len(s) for s in (seen, extra, last)],
        initial=first,
        supplementary=again,
        repaired=repaired,
        original_repeat=field_gate.compare(a, b) if a != b else "same short pattern",
        intervention=field_gate.compare(a, c),
    )


def audit(data):
    d = read(ROOT / "timing/discovery.json")
    v = read(ROOT / "timing/verification.json")
    require(
        data["packets"]
        == sum(
            t["acquisition"]["unique_packets"]
            for t in [d["full"], v["supplementary"], v["repaired"]]
        )
        == 888
        and data["signals_per_scan"]
        == [
            t["acquisition"]["unique_signals"]
            for t in [d["full"], v["supplementary"], v["repaired"]]
        ]
        and data["distinct_signals"] == sum(data["signals_per_scan"]) == 857
        and all(sha(Path(k).read_bytes()) == v for k, v in data["sources"].items())
        and data["intervention"]["consistent_with_recovery"]
        and d["plan"] == field_gate.settings(),
        "different population or plan",
    )
    for name, h in [
        ("initial", d["full"]),
        ("supplementary", v["supplementary"]),
        ("repaired", v["repaired"]),
    ]:
        q = data[name]
        require(
            q["starts"] == 4091 * 8 * h["acquisition"]["points"]
            and q["unresolved"] == q["insufficient_distance"] == 0
            and q["min_distance"] >= 3
            and q["booked"] == h["booked"]["returns"],
            "native screening mismatch",
        )
        require(
            q["census"]
            == {k: {j: r[j] for j in ["low", "high", "switching"]} for k, r in h["census"].items()},
            "native votes differ",
        )
    return sum(data[k]["starts"] for k in ("initial", "supplementary", "repaired"))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--engine", required=True, type=Path, help="your local build of tests/field-gate.cpp"
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--download", action="store_true")
    g.add_argument("--from-dir", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    result = verify(o.engine, o.from_dir)
    starts = audit(result)
    if o.out or o.check:
        publish(o.out or ROOT / "timing/native.json", result, o.check)
    print("native gate", digest(result), starts, "starts")


if __name__ == "__main__":
    main()
