"""Regrade the published reduced harmonics or a fresh raw import."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from nullbench.model import digest, read, require
from nullbench.nonlinear import replay
from tools.diode_data import REV, inputs


def run(
    source=Path("bench/archives/diodes/reductions.json"),
    out=Path("output/diodes.json"),
    check=False,
):
    series = read(source)
    lock = inputs()
    require(
        set(series["records"]) == set(lock) and series["source_revision"] == REV, "wrong reduction"
    )
    result = replay(series)
    if not check:
        from nullbench.storage import put_once

        put_once(
            out, (json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
        )
    require(digest(read(out)) == digest(result), "scope report changed")
    print(
        "Sources",
        result["acquisitions"],
        "matched",
        result["regular_pair"],
        "altered",
        result["altered_pairs"],
    )
    print("Budget 0 through 3", result["policy"]["hits_at_budget"])
    for name, r in result["cases"].items():
        print(name, r["status"], r["witness"], r["unavailable"])
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=Path("bench/archives/diodes/reductions.json"))
    p.add_argument("--out", type=Path, default=Path("output/diodes.json"))
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.source, a.out, a.check)
