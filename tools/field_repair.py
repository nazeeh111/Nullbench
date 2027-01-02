"""Replay the original gate selector and verify the repaired measurements."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_intervention as study
from tools.field_source import ROOT, frozen, lock, publish
from tools.field_timing import Bench
from tools.field_words import recipe


def fingerprint():
    return frozen(
        "repair",
        [
            "tools/field_repair.py",
            "docs/FIELD-REPAIR.md",
            "bench/field-timing-lock.json",
            "output/field/timing/discovery.json",
        ],
    )


def version():
    return (lock(study.fingerprint(), "timing"), lock(fingerprint(), "repair"))


def original(choice, stamp, calculated):
    require(
        choice["lock"] == stamp and choice["plan"] == recipe(choice["proof"]),
        "different release plan",
    )
    result = dict(format="nullbench-timing/1", lock=stamp, **calculated)
    require(digest(result) == digest(choice), "changed first sweep")
    return result


def run(base, path, check):
    stamp, fix = version()
    folder = base / "timing"
    proposal = folder / "discovery.json"
    choice = read(proposal)
    before = Bench("before", path).load()
    first = original(choice, stamp, study.discover(before))
    publish(proposal, first, True)
    print("original bytes matched", digest(first), flush=True)
    after = Bench("after", path).load()
    data = dict(
        format="nullbench-timing/1",
        lock=stamp,
        comparison=fix,
        discovery=digest(choice),
        **study.compare(before, after, choice),
    )
    publish(folder / "verification.json", data, check)
    print("repair", digest(data), flush=True)
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--download", action="store_true")
    src.add_argument("--from-dir", type=Path)
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    run(ROOT, o.from_dir, o.check)


if __name__ == "__main__":
    main()
