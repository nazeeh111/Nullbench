"""Record inputs to the structural stress experiment before selecting alternatives."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from nullbench.model import canonical, digest, read, require
from nullbench.storage import put_once
from tools.freeze import verify

LOCK = Path("bench/redesign-lock.json")
ROOT = Path("output/redesign")


def snapshot():
    refs = sorted(Path("bench/specs").glob("*/*.json"))
    require(len(refs) == 11, "family inventory changed")
    files = (
        refs
        + [Path("results/suites") / p.name for p in refs]
        + [
            Path("docs/RECHALLENGE.md"),
            Path("tools/hypotheses.py"),
            Path("nullbench/journal.py"),
            Path("nullbench/agent.py"),
            Path("nullbench/search.py"),
            Path("tools/evaluate.py"),
        ]
    )
    return dict(
        format="nullbench-branch-transfer/1",
        policy=digest(verify()),
        sha256={str(f): hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    )


def verify_study():
    cfg = read(LOCK)
    require(cfg == snapshot(), "changed structural study input")
    return cfg


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--init", action="store_true")
    if p.parse_args().init and not LOCK.exists():
        require(not ROOT.exists(), "structural results already exist")
        put_once(LOCK, (canonical(snapshot()) + "\n").encode())
    print(digest(verify_study()))
