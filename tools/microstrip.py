"""Later external transfer test, separated from policy-development evidence."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from pathlib import Path

from nullbench.agent import POLICIES
from nullbench.model import read, require, save
from nullbench.rf import evaluate_network, touchstone

from .freeze import verify
from .transfer import episode


def load():
    for k, v in read("bench/transfer-lock.json").items():
        require(
            hashlib.sha256(Path(k).read_bytes()).hexdigest() == v,
            "frozen transfer assumptions changed",
        )
    root = Path("bench/archives/microstrip")
    files = read(root / "sources.json")
    tables = {}
    for name, row in sorted(files.items()):
        p = root / name
        require(
            hashlib.sha256(p.read_bytes()).hexdigest() == row["sha256"],
            "microstrip archive changed",
        )
        if name.endswith(".s2p"):
            tables[name] = touchstone(p)
    control = tables.pop("trl_line_0_0mm.s2p")
    require(len(tables) == 7, "missing measured line")
    highest = control[-1]["hz"]
    compare = {}
    for name, rows in tables.items():
        require([r["hz"] for r in rows] == [r["hz"] for r in control], "frequency mismatch")
        compare[name] = [
            {
                "hz": r["hz"],
                "s21_db": r["s21_db"] - c["s21_db"],
                "s12_db": r["s12_db"] - c["s12_db"],
                "s21_degrees": r["s21_degrees"] - c["s21_degrees"],
            }
            for r, c in zip(rows, control)
            if r["hz"] * 100 >= highest
        ]
    axis = [x["hz"] for x in next(iter(compare.values()))]
    contract = dict(
        guard_db=0.1,
        legacy_hz=[axis[0], axis[(len(axis) - 1) // 20], axis[(len(axis) - 1) // 10]],
        bands=[dict(lo=axis[0], hi=axis[-1], label="transmission", minimum_db=-1, maximum_db=1)],
    )
    return contract, compare


def run(out):
    lock = verify()
    c, tables = load()
    result = {}
    for name, rows in tables.items():
        target = evaluate_network(rows, c)
        policies = {}
        if target["status"] != "legacy_blocked":
            for p in (*POLICIES, "diverse"):
                seeds = lock["random_baseline_seeds"] if p == "random" else [17]
                policies[p] = [episode(rows, c, p, seed) for seed in seeds]
        result[name] = {"target": target, "agents": policies}
        print(
            name,
            target["status"],
            target["failing"],
            [(k, sum(x["found"] for x in v)) for k, v in policies.items()],
        )
    save(
        out / "microstrip.json",
        {
            "format": "nullbench-microstrip/1",
            "cases": result,
            "contract": c,
            "source": "Hatab SRM fixture, scalar substitution against zero-offset through",
            "outcomes": dict(Counter(a["target"]["status"] for a in result.values())),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("results"))
    run(parser.parse_args().out)
