"""Bounded, read-only extraction of recorded timing-event and gate-return measurements.

Treat the measurement archive as data. No unpacking, deserialization of
executable objects, hardware connection or execution of archived software.
"""

from __future__ import annotations

import csv
import gzip
import io
import math
import re
import struct
import tarfile
from pathlib import Path

from nullbench.model import decode, digest, read, require
from tools.field_source import Archive, sha
from tools.field_words import LANES

PIN = "a1b88cb5f67dcacf910138b5526d9e45c5a13eb68023647191bc0b9d0e8818b3"
STEM = "diagnostics/pm12/tdc_live120/evidence-four-cfd-"
BUNDLE = "raw-and-procedures.tar.gz"
CHANNELS = (12, 10, 8, 6)
SIZE = 4095
FULL = 101
SMALL = 20


class Bench(Archive):
    def __init__(self, phase, path=None):
        require(phase in ("before", "after"), "unknown intervention")
        meta = read("bench/field-timing.json")
        require(digest(meta) == PIN, "wrong timing index")
        self.key = "timing-" + phase
        self.path = Path(path) if path is not None else None
        self.url = (
            "https://raw.githubusercontent.com/" + meta["source"] + "/" + meta["revision"] + "/"
        )
        prefix = STEM + ("repaired-" if phase == "after" else "") + "20261110/"
        self.entries = meta["files"]
        self.prefix = {k.removeprefix(prefix): k for k in self.entries if k.startswith(prefix)}
        require(
            set(self.prefix) == {BUNDLE, "gate-phase.csv", "tdc-phase.csv", "sha256.json"},
            "wrong capture list",
        )

    def get(self, name):
        # The original file names recur in the two different scans.
        if self.path is not None:
            require(not (self.path / name).exists(), "keep before and after in separate subfolders")
        return super().get(name)

    def load(self):
        manifest = decode(self.get("sha256.json"))
        blobs = {n: self.get(n) for n in [BUNDLE, "gate-phase.csv", "tdc-phase.csv"]}
        require(all(manifest[n] == sha(b) for n, b in blobs.items()), "different original digest")
        return blobs


def table(raw, fields, lines):
    r = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(
        r.fieldnames is not None
        and len(set(r.fieldnames)) == len(r.fieldnames)
        and set(fields) <= set(r.fieldnames),
        "changed columns",
    )
    rows = list(r)
    require(
        len(rows) == lines and all(None not in row and None not in row.values() for row in rows),
        "incomplete scan",
    )
    return rows


def members(content):
    """Read only the required byte arrays and packed gate records, with a size bound."""
    out = {}
    total = 0
    with tarfile.open(fileobj=io.BytesIO(content), mode="r|gz") as ar:
        for i, t in enumerate(ar):
            total += t.size
            require(
                i < 5000 and 0 <= t.size <= 20_000_000 and total < 70_000_000, "oversize archive"
            )
            name = t.name.removeprefix("./")
            if not (name.endswith(".json.gz") or name.endswith(".bin")):
                continue
            if name.startswith("/") or ".." in name.split("/"):
                raise ValueError("unsafe member")
            require(t.isreg() and name not in out and t.size <= 200000, "ambiguous record")
            raw = ar.extractfile(t).read()
            require(len(raw) == t.size, "incomplete member")
            out[name] = raw
    return out


def load_frame(raw):
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        blob = stream.read(3_000_001)
    require(len(blob) <= 3_000_000, "oversize frame")
    data = decode(blob)
    rows = data["channels"]
    require(
        len(rows) == 8 and [v["logical"] for v in rows] == list(LANES), "unknown logical wiring"
    )
    lanes = {}
    counts = {}
    for v in rows:
        k = v["logical"]
        require(
            v["valid"] is True
            and v["slot"] == 7
            and v["channel"] == 2 * (k - 8) + 1
            and len(v["words"]) == SIZE
            and all(type(a) is int and 0 <= a <= 255 for a in v["words"]),
            "bad gate sample",
        )
        lanes[k] = bytes(v["words"])
        require(v["previous"] in (0, 1), "missing initial level")
        counts[k] = rises(lanes[k]) + int(v["previous"] == 0 and v["words"][0] % 2 == 1)
        require(counts[k] == sum(t["edge_count"] for t in v["phase_records"]), "raw edge count")
    return lanes, counts


def rises(raw):
    # Bit zero comes first in each captured byte. Count 0 to 1 transitions.
    return sum(((v & ~(v << 1)) & 254).bit_count() for v in raw) + sum(
        x < 128 and y % 2 == 1 for x, y in zip(raw, raw[1:])
    )


def lane(c):
    return 8 + 2 * CHANNELS.index(c)


def index(raw):
    rows = table(
        raw, ["pm_channel", "dac_code", "logical_lane", "gate", "rising_edges", "error"], 808
    )
    counts = {}
    for r in rows:
        c, k, d = (int(r[a]) for a in ("pm_channel", "logical_lane", "dac_code"))
        key = (c, d, k)
        require(
            c in CHANNELS
            and r["gate"] in ("A", "B")
            and k == lane(c) + (r["gate"] == "B")
            and 0 <= d <= 65535
            and key not in counts,
            "unexpected routing",
        )
        require(
            bool(r["rising_edges"]) != bool(r["error"]) and r["error"] in ("", "no rising edges"),
            "unexpected gate report",
        )
        counts[key] = int(r["rising_edges"] or 0)
    return counts


def scans(records, n):
    names = {}
    for path in records:
        match = re.search(r"(?:^|/)gate-scan" + str(n) + r"/ch(\d+)-(\d+)-(\d+)\.json\.gz$", path)
        if match:
            c, j, d = map(int, match.groups())
            require(
                c in CHANNELS and 0 <= j < n and 0 <= d <= 65535 and (c, j) not in names,
                "invalid gate ordering",
            )
            names[c, j] = (d, path)
    require(len(names) == n * 4, "missing scan")
    for c in CHANNELS:
        codes = [names[c, j][0] for j in range(n)]
        require(
            codes == sorted(set(codes)) and codes[0] == 0 and codes[-1] == 65535,
            "unexpected sweep grid",
        )
        for j in range(n):
            d, p = names[c, j]
            yield c, d, records[p]


def tdc(rows, records):
    """Check the entire event-count screen independently on all twelve outputs."""
    fields = ("pm_channel", "port", "phase_bin", "fine_mean_circular", "count")
    reports = table(rows, fields, 100)
    refs = {(int(r["port"]), int(r["phase_bin"])): r for r in reports}
    require(len(refs) == 100, "duplicate delay setting")
    matches = {}
    for name, body in records.items():
        m = re.search(
            r"(?:^|/)tdc-scan/p([0-3])-(phase\d+|discover|quiet-before|quiet-after)/tdc(\d+)\.bin$",
            name,
        )
        if m:
            p, b, k = m.groups()
            key = (int(p), b, int(k))
            require(
                1 <= int(k) <= 12
                and key not in matches
                and len(body) <= 256
                and len(body) % 2 == 0,
                "unexpected counter",
            )
            matches[key] = body
    require(len(matches) == 4 * 28 * 12, "missing event files")
    total = 0
    quiet = 0
    routed = 0
    mean_ok = 0
    for p, c in enumerate(CHANNELS):
        for label, num in [("quiet-before", 0), ("quiet-after", 0), ("discover", 16)] + [
            ("phase" + str(i), 128) for i in range(24, 49)
        ]:
            for k in range(1, 13):
                body = matches[p, label, k]
                require(len(body) == (num * 2 if k == c else 0), "event loss or wrong path")
                if k != c:
                    continue
                if label.startswith("quiet"):
                    quiet += 1
                elif label == "discover":
                    routed += num
                else:
                    r = refs[p, int(label[5:])]
                    require(
                        int(r["pm_channel"]) == c and int(r["count"]) == num, "counter mismatch"
                    )
                    values = [x & 127 for (x,) in struct.iter_unpack("<H", body)]
                    angle = [v * math.tau / 128 for v in values]
                    a = math.atan2(sum(math.sin(t) for t in angle), sum(math.cos(t) for t in angle))
                    diff = a * 128 / math.tau - float(r["fine_mean_circular"])
                    require(abs(math.remainder(diff, 128)) < 0.00001, "different fine counts")
                    mean_ok += 1
                    total += num
    return dict(
        phase_events=total,
        paths=4,
        discovery=routed,
        quiet_windows=quiet,
        mean_checks=mean_ok,
        wrong_path=0,
        missing_events=0,
    )
