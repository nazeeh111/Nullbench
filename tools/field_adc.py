"""Measure what calibration can recover with two physically separate converter sweeps."""

from __future__ import annotations

import argparse
import csv
import io
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_linear import Point, can_fit, contradiction, grade, propose, synthesize
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha

PIN = "a5fe50bbdd9b7ae0ab5f1bb4cec431d43c3b3e7f821cd4798af3aabc9fbc8821"
MODEL = {
    "c3": dict(u=1000, reference=2000, limit=5000),
    "loop": dict(u=4000, reference=0, limit=2000),
}
FILES = {
    "loop": ["sweep_cal.csv", "sweep_eval.csv"],
    "c3": ["20261030_sweep291_points.csv", "20261030_sweep33_100nF_points.csv"],
}


class Converters(Archive):
    def __init__(self, key, path=None):
        data = read("bench/field-adc.json")
        require(digest(data) == PIN, "wrong converter index")
        info = data[key]
        self.key = key
        self.entries = info["files"]
        self.url = (
            "https://raw.githubusercontent.com/" + info["source"] + "/" + info["revision"] + "/"
        )
        self.path = Path(path) if path is not None else None
        self.prefix = {Path(n).name: n for n in self.entries}


def fingerprint():
    return frozen(
        "adc",
        [
            "bench/field-adc.json",
            "tools/field_adc.py",
            "tools/field_linear.py",
            "docs/FIELD-ADC.md",
        ],
    )


def milli(value):
    q = Decimal(value) * 1000
    require(q.is_finite() and q == int(q) and abs(q) <= 10000000, "unexpected resolution")
    return int(q)


def parse(key, raw):
    data = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    points = []
    dropped = []
    for i, r in enumerate(data):
        if key == "loop":
            y = milli(r["code"])
            x = milli(r["raw_mean"])
            require(y == i * 1000, "missing command")
        else:
            if r["index"].startswith("#"):
                continue
            y = milli(r["true_mv"])
            x = milli(r["raw_code"])
            if y >= 3000000 and x < 8000:
                dropped.append(i)
                continue
        require(0 <= x <= 4095000 and 0 <= y <= 3500000, "bad measurement")
        points.append(Point(i, x, y))
    require(key != "loop" or len(points) == 256, "incomplete loop")
    return sorted(points, key=lambda p: (p.y, p.index)), dropped


def window(key, points):
    if key == "loop":
        return points
    return [p for p in points if 100000 <= p.y <= 2700000]


def alias(points):
    # Interface returns the rounded integer raw mean. Identical reports
    # require identical answers from every deterministic code-only decoder.
    eligible = [p for p in points if 100000 <= p.y <= 3200000]
    matches = [
        (a, b) for a, b in combinations(eligible, 2) if (a.x + 500) // 1000 == (b.x + 500) // 1000
    ]
    if not matches:
        return dict(status="none")
    a, b = max(matches, key=lambda ab: ab[1].y - ab[0].y)
    required = max(0, b.y - a.y - 4000) // 2
    return dict(
        status="conflict" if required > 25000 else "overlap",
        settings=[a.index, b.index],
        target_uv=[a.y, b.y],
        code=(a.x + 500) // 1000,
        minimum_error_uv=required,
        identical_means=a.x == b.x,
    )


def find(points, targets, radius):
    selected = [min(points, key=lambda p: (abs(p.y - v), p.index)) for v in targets]
    if len({p.index for p in selected}) != len(targets) or any(
        abs(p.y - y) > radius for p, y in zip(selected, targets, strict=True)
    ):
        return None
    return selected


def test(points, settings):
    if points is None:
        return dict(status="unavailable")
    m = contradiction(points, **settings)
    allow = settings["reference"] + settings["limit"]
    single = [can_fit(group, settings["u"], allow) for group in combinations(points, 3)]
    both = [can_fit(group, settings["u"], allow) for group in combinations(points, 2)]
    m.update(
        recoverable_triples=sum(single),
        fittable_pairs=sum(both),
        index=[p.index for p in points],
        status="verified" if m["decisive"] and not any(single) and all(both) else "not-verified",
    )
    return m


def design(a):
    results = {}
    for key, settings in MODEL.items():
        raw = a[key].get(FILES[key][0])
        points, dropped = parse(key, raw)
        require(not dropped, "unexpected pilot exclusions")
        menu = window(key, points)
        selection, proof = propose(menu, **settings)
        info = dict(
            file=sha(raw),
            length=len(points),
            menu=len(menu),
            witness=proof,
            independent=test(selection, settings),
        )
        if key == "c3":
            info["coverage"] = (
                min(x.y for x in points) <= 100000
                and max(x.y for x in points) >= 3200000
                and len(points) >= 10
            )
            info["alias"] = alias(points)
        else:
            program = synthesize(menu, settings["u"], settings["limit"])
            info["decoder"] = program
            info["reserves"] = [synthesize(menu, t, settings["limit"]) for t in (9000, 12000)]
            if program["status"] == "designed":
                info["calibration"] = grade(program, menu, program["radius_milli"], settings["u"])
                require(info["calibration"]["passed"], "model does not fit its calibration")
        results[key] = info
    return results


def verify(a, proposal):
    results = {}
    for key, settings in MODEL.items():
        original = proposal[key]
        data = a[key].get(FILES[key][1])
        require(sha(data) != original["file"], "same sweep")
        points, dropped = parse(key, data)
        require(key != "c3" or len(points) + len(dropped) == 33, "wrong recheck sweep")
        menu = window(key, points)
        chosen = find(menu, original["witness"]["targets"], 0 if key == "loop" else 150000)
        result = dict(
            file=sha(data),
            length=len(points) + len(dropped),
            excluded=dropped,
            menu=len(menu),
            test=test(chosen, settings),
        )
        result["matched_targets"] = [r.y for r in chosen] if chosen else []
        if key == "c3":
            pair = find(
                [p for p in points if 100000 <= p.y <= 3200000],
                original["alias"]["target_uv"],
                70000,
            )
            result["alias"] = alias(pair) if pair else dict(status="unavailable")
            result["descriptive_alias"] = alias(points)
        else:
            decoder = original["decoder"]
            if decoder["status"] == "designed":
                result["actual"] = grade(decoder, points, settings["limit"], 0)
                result["guarded"] = grade(decoder, points, settings["limit"], settings["u"])
            result["reserves"] = [
                dict(
                    guard=p["guard"],
                    pieces=p["pieces"],
                    direct=grade(p, points, settings["limit"], 0),
                    guarded=grade(p, points, settings["limit"], settings["u"]),
                )
                for p in original["reserves"]
            ]
        results[key] = result
    return results


def run(root, path, stage, check):
    stamp = lock(fingerprint(), "adc")
    sources = {k: Converters(k, path) for k in MODEL}
    target = root / "adc/discovery.json"
    if stage == "discover":
        item = dict(format="nullbench-field-adc/1", lock=stamp, plans=design(sources))
    else:
        d = read(target)
        require(d["lock"] == stamp, "different calibration")
        item = dict(
            format="nullbench-field-adc-check/1",
            lock=stamp,
            discovery=digest(d),
            results=verify(sources, d["plans"]),
        )
        target = root / "adc/verification.json"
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
