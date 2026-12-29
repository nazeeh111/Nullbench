"""Lock the active-filter transfer protocol and policy prior to scoring."""

import argparse
import hashlib
from pathlib import Path

from nullbench.forest import atlas
from nullbench.model import Spec, canonical, digest, read, require
from nullbench.storage import put_once
from tools.freeze import verify
from tools.opamps import GBWS, families, response

ROOT = Path("output/active")
LOCK = Path("bench/active-lock.json")
FILES = (
    "docs/ACTIVE.md",
    "tools/opamps.py",
    "nullbench/forest.py",
    "nullbench/agent.py",
    "nullbench/search.py",
    "nullbench/model.py",
    "tools/evaluate.py",
    "tools/development.py",
)


def actual():
    ref = {}
    for raw, _, _, p in families():
        s = Spec.parse(raw)
        control, proof = response(s.name, dict(x=p[0], y=p[1], ft=GBWS[1]))
        partition = atlas(s, control)
        require(
            all(t == "pass" for parts in partition["ranges"].values() for _, _, t in parts),
            "reference must pass everywhere",
        )
        ref[s.name] = digest([raw, partition, proof])
    require(len(ref) == 5, "incorrect reference set")
    return dict(
        format="nullbench-active-lock/1",
        original_policy=digest(verify()),
        references=ref,
        files={path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in FILES},
    )


def locked():
    d = read(LOCK)
    require(d == actual(), "active protocol, model or policy has changed")
    return d


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--init", action="store_true")
    args = p.parse_args()
    if args.init and not LOCK.exists():
        require(not ROOT.exists(), "active studies already exist")
        put_once(LOCK, (canonical(actual()) + "\n").encode())
    print("Verified active transfer lock", digest(locked()))
