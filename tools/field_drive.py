"""An aggregate-only, two-stage, date-blocked comparison on historical Drive Stats."""

from __future__ import annotations

import argparse
import csv
import io
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha

BEFORE = tuple(f"2016-05-{i:02d}.csv" for i in range(25, 32))
AFTER = tuple(f"2016-06-{i:02d}.csv" for i in range(1, 31))
FIELDS = (
    "date",
    "serial_number",
    "model",
    "capacity_bytes",
    "failure",
    "smart_9_raw",
    "smart_5_normalized",
    "smart_5_raw",
    "smart_187_raw",
    "smart_197_raw",
)
ENDPOINTS = ("operator", "media", "both", "prior")
STATES = ("yes", "no", "unknown")


def fingerprint():
    return frozen("drive", ["bench/field-bb.json", "docs/FIELD-DRIVES.md", "tools/field_drive.py"])


@dataclass(frozen=True)
class Day:
    model: str
    capacity: int
    flag: int
    hours: int
    norm: int
    realloc: int
    uncorrected: int
    pending: int

    @property
    def stratum(self):
        return self.model, self.capacity, self.uncorrected >= 0


def number(value):
    if not value or not value.isascii() or not value.isdigit() or len(value) > 22:
        return -1
    return int(value)


def snapshot(name, raw):
    reader = csv.reader(
        io.TextIOWrapper(io.BytesIO(raw), encoding="ascii", newline=""), strict=True
    )
    header = next(reader)
    require(len(set(header)) == len(header) and set(FIELDS) <= set(header), "unknown header")
    idx = [header.index(x) for x in FIELDS]
    table = {}
    n = flag = dupes = 0
    for row in reader:
        require(len(row) == len(header), "wrong source width")
        date, serial, model, cap, f, hours, norm, realloc, unc, pending = [row[i] for i in idx]
        require(date == name[:-4] and f in ("0", "1"), "invalid date or failure field")
        n += 1
        flag += int(f)
        if not serial or serial in table:
            dupes += 1
            table[serial] = None
            continue
        require(not unc or number(unc) >= 0, "unexpected uncorrectable counter")
        table[serial] = Day(
            model,
            number(cap),
            int(f),
            number(hours),
            number(norm),
            number(realloc),
            number(unc),
            number(pending),
        )
    return table, dict(day=name[:-4], rows=n, flags=flag, duplicates_or_blank=dupes, file=sha(raw))


def days(archive, names):
    for i, (name, raw) in enumerate(archive.stream(names)):
        require(name == names[i], "unexpected date order")
        yield snapshot(name, raw)


def usable(v):
    return bool(
        v
        and v.model
        and v.capacity > 0
        and v.flag == 0
        and v.hours > 0
        and v.norm > 0
        and v.realloc == 0
        and v.uncorrected <= 0
        and v.pending >= 0
    )


def related(a, b):
    return a.stratum == b.stratum and a.norm == b.norm and a.hours <= b.hours


def cohort(daily):
    active = {}
    sources = []
    for day, (rows, counts) in enumerate(daily):
        sources.append(counts)
        if day == 0:
            active = {k: (v, v.pending == 0) for k, v in rows.items() if usable(v)}
        else:
            active = {
                k: (rows[k], clean)
                for k, (a, clean) in active.items()
                if usable(rows.get(k)) and related(a, rows[k])
            }
    require(len(sources) == len(BEFORE), "incomplete initial period")
    return (
        {k: v for k, (v, _) in active.items()},
        sum(clean and v.pending > 0 for v, clean in active.values()),
        sources,
    )


def pair(units):
    pools = defaultdict(set)
    for key, v in units.items():
        if v.pending == 0:
            pools[v.stratum].add(key)
    pairs = []
    for key in sorted(
        (k for k, v in units.items() if v.pending > 0), key=lambda k: (units[k].hours, k)
    ):
        v = units[key]
        pool = pools[v.stratum]
        best = min(((abs(units[other].hours - v.hours), other) for other in pool), default=None)
        if best and best[0] <= 720:
            pairs.append([key, best[1]])
            pool.remove(best[1])
    return pairs


def propose(a):
    units, new, sources = cohort(days(a, BEFORE))
    pairs = pair(units)
    lists = sorted((k, v.pending > 0) for k, v in units.items())
    # Only one commitment for the entire assignment leaves memory.
    return (
        dict(
            sources=sources,
            eligible=len(units),
            alerts=sum(v.pending > 0 for v in units.values()),
            new_since_first=new,
            pairs=len(pairs),
            assignment=digest([lists, pairs]),
        ),
        units,
        pairs,
    )


@dataclass
class Later:
    seen: int = 0
    flag: int = 0
    indication: int = 0
    missing: int = 0
    incomplete_counter: int = 0

    def add(self, day, initial, record):
        if self.flag:
            return
        if not record or (record.model, record.capacity) != (initial.model, initial.capacity):
            self.missing += 1
            return
        self.seen += 1
        reported = initial.uncorrected >= 0
        if record.realloc < 0 or reported and record.uncorrected < 0:
            self.incomplete_counter += 1
        if not self.indication and (record.realloc > 0 or reported and record.uncorrected > 0):
            self.indication = day
        if record.flag:
            self.flag = day

    def verdicts(self):
        coverage = self.seen == len(AFTER)
        operator = "yes" if self.flag else "no" if coverage else "unknown"
        media = (
            "yes"
            if self.indication
            else "no"
            if (coverage or self.flag) and not self.missing and not self.incomplete_counter
            else "unknown"
        )
        both = (
            "no"
            if "no" in (operator, media)
            else "yes"
            if operator == media == "yes"
            else "unknown"
        )
        prior = both
        if both == "yes" and self.indication == self.flag:
            prior = "unknown" if self.missing or self.incomplete_counter else "no"
        return dict(operator=operator, media=media, both=both, prior=prior)


def tally(labels, keys):
    out = {}
    for field in ENDPOINTS:
        counter = Counter(labels[k][field] for k in keys)
        out[field] = {s: counter[s] for s in STATES}
    return dict(n=len(keys), counts=out)


def matched(labels, pairs):
    summary = {}
    for field in ENDPOINTS:
        counts = Counter((labels[k][field], labels[j][field]) for k, j in pairs)
        table = {x: {y: counts[x, y] for y in STATES} for x in STATES}
        minimum = sum(n * ((x == "yes") - (y != "no")) for (x, y), n in counts.items())
        maximum = sum(n * ((x != "no") - (y == "yes")) for (x, y), n in counts.items())
        summary[field] = dict(cells=table, excess_min=minimum, excess_max=maximum)
    return dict(
        n=len(pairs),
        alert=tally(labels, [k for k, _ in pairs]),
        control=tally(labels, [j for _, j in pairs]),
        endpoints=summary,
    )


def follow(a, units, pairs):
    outcomes = {key: Later() for key in units}
    sources = []
    for day, (rows, meta) in enumerate(days(a, AFTER), 1):
        sources.append(meta)
        for key, initial in units.items():
            outcomes[key].add(day, initial, rows.get(key))
    require(len(sources) == len(AFTER), "incomplete follow-up")
    labels = {k: v.verdicts() for k, v in outcomes.items()}
    groups = {}
    for key, supported in (("all", None), ("reported", True), ("absent", False)):
        keys = [
            j for j, v in units.items() if supported is None or (v.uncorrected >= 0) == supported
        ]
        subset = [
            (x, y)
            for x, y in pairs
            if supported is None or (units[x].uncorrected >= 0) == supported
        ]
        groups[key] = dict(
            alert=tally(labels, [k for k in keys if units[k].pending > 0]),
            control=tally(labels, [k for k in keys if units[k].pending == 0]),
            matched=matched(labels, subset),
        )
    return dict(sources=sources, groups=groups)


def run(folder, path, stage, check):
    seal = lock(fingerprint(), "drive")
    archive = Archive("bb", path)
    decision, units, pairs = propose(archive)
    item = dict(format="nullbench-field-drive/1", lock=seal, **decision)
    target = folder / "drive" / "discovery.json"
    if stage == "verify":
        require(read(target) == item, "different cohort")
        target = folder / "drive" / "verification.json"
        item = dict(
            format="nullbench-field-drive-check/1",
            lock=seal,
            discovery=digest(item),
            **follow(archive, units, pairs),
        )
    publish(target, item, check)
    print(stage, digest(item), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    run(args.root, args.from_dir, args.stage, args.check)


if __name__ == "__main__":
    main()
