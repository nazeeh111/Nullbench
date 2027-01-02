"""Stress two fixed impedance rules and one relative-change rule on a separate series."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_impedance as lab
from tools import field_ratio as ratio
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha

CELLS = tuple(f"N{temp}_CB{i}" for temp in (10, 20) for i in range(1, 5))
TAG = "27b1b031adb02beda788f347fb80a8a10812ce39057bad96f3c28c16158a6706"


def fingerprint():
    return frozen(
        "cold",
        [
            "bench/field-pair-lock.json",
            "bench/field-cold.json",
            "docs/FIELD-COLD.md",
            "tools/field_ratio.py",
            "tools/field_cold.py",
            "output/field/cold/pilot.json",
            "output/field/pair/verification.json",
        ],
    )


class Cold(Archive):
    def __init__(self, source=None):
        data = read("bench/field-cold.json")
        require(digest(data) == TAG, "different cold study")
        self.key = "eis"
        self.entries = data["files"]
        self.url = (
            "https://raw.githubusercontent.com/" + data["source"] + "/" + data["revision"] + "/"
        )
        self.path = Path(source) if source is not None else None
        self.prefix = {Path(n).name: n for n in self.entries}
        require(len(self.prefix) == len(self.entries) == 24, "wrong cold archive")


def pilot(path):
    a = lab.Spectra(path)
    cases = []
    for c in ("CA1", *lab.CELLS):
        rows = lab.observations(a.get("EIS_" + c + ".txt"))
        capacities = lab.capacities(a.get("cap_" + c + ".txt"))
        dates = lab.order(a.get("cyc_" + c + ".txt"))
        cases.append((rows, dates, capacities))
    return dict(format="nullbench-field-ratio-pilot/1", **ratio.train(cases))


def targets(stage):
    require(stage in ("discover", "verify"), "invalid task")
    return [
        p + c + ".txt"
        for c in CELLS
        for p in (("EIS_",) if stage == "discover" else ("cap_", "cyc_"))
    ]


def discover(a, fit):
    models = read(ROOT / "pair/pilot.json")["plans"]
    result = []
    for c in CELLS:
        blob = a.get("EIS_" + c + ".txt")
        rows = lab.observations(blob)
        predictions = {k: lab.predict(v, rows) for k, v in models.items()}
        predictions["relative"] = ratio.call(fit["plan"], rows)
        result.append(dict(cell=c, length=len(rows), file=sha(blob), predictions=predictions))
    return result


def evaluate(a, alerts):
    out = []
    for cell, p in zip(CELLS, alerts, strict=True):
        raw = a.get("cap_" + cell + ".txt")
        ids = a.get("cyc_" + cell + ".txt")
        cap = lab.capacities(raw)
        times = lab.order(ids)
        require(len(cap) == p["length"] and p["cell"] == cell, "misaligned experiment")
        result = {}
        for k, v in p["predictions"].items():
            values = lab.verify(v, cap, times)
            if not v.get("eligible", True):
                values["status"] = "abstained"
            result[k] = values
        out.append(dict(cell=cell, measurements=[sha(raw), sha(ids)], grades=result))
    return out


def run(root, path, stage, check):
    lock(lab.fingerprint(), "pair")
    target = root / "cold"
    if stage == "pilot":
        result = pilot(path)
        name = "pilot"
    else:
        version = lock(fingerprint(), "cold")
        fit = read(target / "pilot.json")
        require(fit == read(ROOT / "cold/pilot.json"), "different training")
        a = Cold(path)
        if stage == "discover":
            name = "discovery"
            result = dict(
                format="nullbench-field-cold/1",
                lock=version,
                pilot=digest(fit),
                alerts=discover(a, fit),
            )
        else:
            name = "verification"
            d = read(target / "discovery.json")
            require(d["lock"] == version and d["pilot"] == digest(fit), "different forecasts")
            result = dict(
                format="nullbench-field-cold-check/1",
                lock=version,
                discovery=digest(d),
                results=evaluate(a, d["alerts"]),
            )
    publish(target / (name + ".json"), result, check)
    print(stage, digest(result), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("pilot", "discover", "verify"))
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    run(args.root, args.from_dir, args.stage, args.check)


if __name__ == "__main__":
    main()
