"""Untuned transfer to new bearings from a second file collection."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_clock
from tools.field_bearing import (
    BAND,
    FIRST,
    KAT_BANDS,
    ORDER_KEYS,
    PRIMARY,
    RECHECK,
    TESTS,
)
from tools.field_lines import check_tone, detect
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha

PIN = "fd374c7823e62b43310a0eb35c610527cc01c359eafed5fc5a69b7724761e014"
MS = (500, 1000, 2000, 4000)
HZ = 64000
FOLLOW = TESTS[2]


def fingerprint():
    return dict(
        previous=field_clock.version(),
        new=frozen(
            "rings",
            [
                "tools/field_rings.py",
                "bench/field-rings.json",
                "docs/FIELD-RINGS.md",
                "bench/field-clock-lock.json",
                "bench/field-spin-lock.json",
            ],
        ),
    )


class Rings(Archive):
    def __init__(self, path=None):
        meta = read("bench/field-rings.json")
        require(digest(meta) == PIN, "changed collection")
        self.key = "rings"
        self.path = Path(path) if path is not None else None
        self.url = (
            "https://raw.githubusercontent.com/" + meta["source"] + "/" + meta["revision"] + "/"
        )
        self.entries = meta["files"]
        self.prefix = {Path(k).name: k for k in self.entries}
        self.units = sorted({k.split("_")[3] for k in self.prefix})
        prior = Archive("pader")
        old = {k.split("_")[3] for k in prior.prefix}
        require(
            len(self.units) == 4
            and len(self.prefix) == len(self.entries) == 8
            and old.isdisjoint(self.units)
            and {v["blob"] for v in prior.entries.values()}.isdisjoint(
                v["blob"] for v in self.entries.values()
            ),
            "reused unit or capture",
        )


def confirmation(line, target, direct):
    return (
        line["score_mdb"] >= RECHECK
        and abs(line["order_ppm"] - target["order_ppm"]) <= BAND
        and sum(v >= 6000 for v in direct["lines_mdb"]) >= 2
    )


def windows(values, speed, targets, durations):
    table = []
    for ms in durations:
        x = values[: ms * 64]
        require(len(x) == ms * 64 and ms in MS, "short window")
        measurements = detect(x, HZ, speed, True)
        for k, t in targets.items():
            f = t["order_ppm"] * speed / 1e6
            direct = check_tone(x, HZ, f, KAT_BANDS[t["carrier"]])
            line = measurements[k]
            table.append(
                dict(
                    race=k,
                    ms=ms,
                    frequency_millihz=round(f * 1000),
                    line=line,
                    direct=direct,
                    accepted=confirmation(line, t, direct),
                )
            )
    return table


def predict(values, speed):
    results = detect(values, HZ, speed, True)
    targets = {k: results[k] for k in ORDER_KEYS if results[k]["score_mdb"] >= PRIMARY}
    menu = windows(values, speed, targets, MS) if targets else []
    cost = {
        k: next((r["ms"] for r in menu if r["race"] == k and r["accepted"]), None) for k in targets
    }
    return dict(scores={k: results[k] for k in ORDER_KEYS}, cost=cost, menu=menu)


def evaluate(values, speed, choice):
    wanted = choice["cost"]
    trials = (
        windows(values, speed, {k: choice["scores"][k] for k in wanted}, [4000]) if wanted else []
    )
    for k, ms in wanted.items():
        if ms is not None and ms < 4000:
            trials.extend(windows(values, speed, {k: choice["scores"][k]}, [ms]))
    return dict(
        trials=trials,
        confirmed=sorted(r["race"] for r in trials if r["accepted"] and r["ms"] == 4000),
        compressed=sorted(
            r["race"] for r in trials if r["accepted"] and r["ms"] == wanted[r["race"]]
        ),
    )


def batch(archive, initial=None):
    first = initial is None
    cond = FIRST if first else FOLLOW
    seen = set() if first else {item["file"] for item in initial.values()}
    cases = {}
    for unit in archive.units:
        name = f"{cond}_{unit}_1.mat"
        raw = archive.get(name)
        sig = sha(raw)
        require(sig not in seen, "reused acquisition")
        seen.add(sig)
        case = dict(file=sig)
        try:
            d = field_clock.motor(raw, name)
        except ValueError as exc:
            if str(exc) != "invalid, short or interrupted sample clock":
                raise
            case["invalid"] = "clock"
        else:
            x, speed = d["signal"], d["rps"]
            case.update(samples=d["count"], speed_millihz=round(speed * 1000))
            if first:
                case["prediction"] = predict(x, speed)
            elif "prediction" in initial[unit]:
                case.update(evaluate(x, speed, initial[unit]["prediction"]))
            else:
                case["invalid"] = "missing initial proposal"
        cases[unit] = case
    return cases


def run(base, path, stage, check):
    stamp = lock(fingerprint(), "rings")
    a = Rings(path)
    file = base / "rings/discovery.json"
    result = dict(format="nullbench-rings/1", lock=stamp, stage=stage)
    if stage == "discover":
        result.update(condition=FIRST, cases=batch(a))
    else:
        first = read(file)
        require(
            first["lock"] == stamp
            and first["condition"] == FIRST
            and set(first["cases"]) == set(a.units),
            "different choices",
        )
        result.update(condition=FOLLOW, discovery=digest(first), cases=batch(a, first["cases"]))
        file = base / "rings/verification.json"
    publish(file, result, check)
    print(stage, digest(result), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--download", action="store_true")
    src.add_argument("--from-dir", type=Path)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    run(o.out, o.from_dir, o.stage, o.check)


if __name__ == "__main__":
    main()
