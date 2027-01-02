"""Replay B0006 with unpurchased post-screen readings physically removed from each CSV."""

from __future__ import annotations

import argparse
import csv
import io
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_charge import COLUMNS, evaluate
from tools.field_source import ROOT, Archive, publish, sha

PIN = "671e933a3b842738848204204a20b90b61b8e905fd30c90c9e18cacb9dcfd143"


class Example(Archive):
    def __init__(self, path=None):
        data = read("bench/field-charge.json")
        require(digest(data) == PIN, "changed B0006 source")
        self.key = "alt"
        self.entries = data["files"]
        self.url = (
            "https://raw.githubusercontent.com/" + data["source"] + "/" + data["revision"] + "/"
        )
        self.path = Path(path) if path is not None else None
        self.prefix = {Path(n).name: n for n in self.entries}


def redact(raw, mask):
    wanted = set(mask)
    out = io.StringIO()
    sink = csv.writer(out, lineterminator="\n")
    sink.writerow(COLUMNS)
    first = None
    paid = 0
    for j, r in enumerate(csv.DictReader(io.StringIO(raw.decode("ascii")))):
        t, v, i = [r[k] for k in COLUMNS]
        ms = round(float(t) * 1000)
        if first is None and -float(i) > 0.5:
            first = ms
        sink.writerow((t, v, i if first is None or not paid or j in wanted else ""))
        if first is not None and ms >= first + 30000:
            paid = 1
    return out.getvalue().encode()


def run(root, path, check=False):
    a = Example(path)
    md = csv.DictReader(io.StringIO(a.get("metadata.csv").decode("ascii")))
    names = [
        row["filename"] for row in md if row["type"] == "discharge" and row["battery_id"] == "B0006"
    ][126:129]
    require(
        len(names) == 3 and set(names) == set(a.prefix) - {"metadata.csv"}, "incorrect discharges"
    )
    reference = read(ROOT / "cell/prune.json")
    source = next(c for c in reference["cases"] if c["cell"] == "B0006")
    original = next(block for block in source["blocks"] if block["first"] == 127)
    first = None
    outcomes = []
    for j, name in enumerate(names):
        trace = a.get(name)
        if j == 0:
            first = evaluate(trace, limit=1400, amperes=2)
            require(
                first["indices"] == original["trials"][0]["selected"], "inconsistent price proof"
            )
        sparse = redact(trace, first["indices"])
        r = evaluate(sparse, frozen=first)
        expected = original["trials"][j]["replay"]
        require(
            r["upper_uah"] == expected["upper_uah"]
            and r["paid"] == expected["samples"]
            and r["status"] == "conditional-shortfall",
            "different masked verdict",
        )
        outcomes.append(
            dict(
                sequence=127 + j,
                capture=sha(trace),
                masked=sha(sparse),
                ms=r["event_ms"],
                extra=r["paid"],
                optimistic_uah=r["upper_uah"],
            )
        )
    data = dict(format="nullbench-field-mask/1", plan=first, observations=outcomes)
    publish(root / "cell/example.json", data, check)
    print(
        "B0006",
        digest(data),
        first["minimum"],
        "readings",
        first["one_fewer_uah"],
        "with one fewer",
    )
    print("Upper bounds in microamp hours", *[r["optimistic_uah"] for r in outcomes])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    opts = p.parse_args()
    run(opts.out, opts.from_dir, opts.check)


if __name__ == "__main__":
    main()
