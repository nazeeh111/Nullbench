"""Freeze a two-tone rule before acquiring any other cell's discharge results."""

from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_pair import GRID, predict, train, verify
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha

TAG = "9297fbfc6839e4f74e4b0fb079153c455605e428000872f44709972c124c57e8"
CELLS = tuple("CA" + str(i) for i in range(2, 9))


def fingerprint():
    return frozen(
        "pair",
        [
            "bench/field-impedance.json",
            "docs/FIELD-PAIR.md",
            "tools/field_pair.py",
            "tools/field_impedance.py",
            "output/field/pair/pilot.json",
        ],
    )


class Spectra(Archive):
    def __init__(self, source=None):
        data = read("bench/field-impedance.json")
        require(digest(data) == TAG, "different impedance source")
        self.key = "eis"
        self.entries = data["files"]
        self.url = (
            "https://raw.githubusercontent.com/" + data["source"] + "/" + data["revision"] + "/"
        )
        self.path = Path(source) if source is not None else None
        self.prefix = {Path(n).name: n for n in self.entries}
        require(len(self.prefix) == len(self.entries) == 24, "wrong impedance archive")


def scaled(raw, k, width):
    data = []
    for line in raw.decode("ascii").splitlines():
        row = [Decimal(x) for x in line.split()]
        require(
            len(row) == width and all(v.is_finite() and abs(v) < 100000 for v in row),
            "invalid measurement",
        )
        data.append(tuple(round(v * k) for v in row))
    require(10 <= len(data) < 10000, "invalid measurement count")
    return data


def observations(raw):
    return scaled(raw, 1000000000, 2 * len(GRID))


def capacities(raw):
    return [x[0] for x in scaled(raw, 1000, 1)]


def order(raw):
    return [x[0] for x in scaled(raw, 1, 1)]


def targets(stage):
    if stage == "pilot":
        return ["EIS_CA1.txt", "cap_CA1.txt", "cyc_CA1.txt"]
    if stage == "discover":
        return ["EIS_" + cell + ".txt" for cell in CELLS]
    require(stage == "verify", "wrong stage")
    return [key + cell + ".txt" for cell in CELLS for key in ("cap_", "cyc_")]


def pilot(source):
    e, c, y = [source.get(n) for n in targets("pilot")]
    rows = observations(e)
    cap = capacities(c)
    indices = order(y)
    require(indices == list(range(len(cap))), "pilot cycle gap")
    fit = train(rows, cap)
    for model in fit["plans"].values():
        claim = predict(model, rows)
        require(
            claim["at"] == model["at"] and verify(claim, cap, indices)["status"] == "confirmed",
            "pilot mismatch",
        )
    return dict(format="nullbench-field-pair-pilot/1", inputs=[sha(v) for v in (e, c, y)], **fit)


def discover(source, fit):
    result = []
    for cell in CELLS:
        raw = source.get("EIS_" + cell + ".txt")
        rows = observations(raw)
        outcomes = {key: predict(plan, rows) for key, plan in fit["plans"].items()}
        result.append(dict(cell=cell, file=sha(raw), length=len(rows), predictions=outcomes))
    return result


def evaluate(source, alerts):
    result = []
    for cell, r in zip(CELLS, alerts, strict=True):
        a, b = [source.get(prefix + cell + ".txt") for prefix in ("cap_", "cyc_")]
        uah = capacities(a)
        dates = order(b)
        require(cell == r["cell"] and len(uah) == r["length"], "wrong capacity series")
        grades = {k: verify(p, uah, dates) for k, p in r["predictions"].items()}
        result.append(dict(cell=cell, measurements=[sha(a), sha(b)], grades=grades))
    return result


def run(folder, path, stage, check):
    source = Spectra(path)
    target = (
        folder
        / "pair"
        / (dict(pilot="pilot", discover="discovery", verify="verification")[stage] + ".json")
    )
    if stage == "pilot":
        result = pilot(source)
    else:
        version = lock(fingerprint(), "pair")
        fit = read(folder / "pair" / "pilot.json")
        require(fit == read(ROOT / "pair" / "pilot.json"), "different pilot")
        if stage == "discover":
            result = dict(
                format="nullbench-field-pair/1",
                lock=version,
                pilot=digest(fit),
                alerts=discover(source, fit),
            )
        else:
            d = read(folder / "pair" / "discovery.json")
            require(d["lock"] == version and d["pilot"] == digest(fit), "wrong signal model")
            result = dict(
                format="nullbench-field-pair-check/1",
                lock=version,
                discovery=digest(d),
                results=evaluate(source, d["alerts"]),
            )
    publish(target, result, check)
    print(stage, digest(result), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("pilot", "discover", "verify"))
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    opts = p.parse_args()
    run(opts.root, opts.from_dir, opts.stage, opts.check)


if __name__ == "__main__":
    main()
