"""Append-only acceptance history for a single physical contract and reference."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .model import canonical, digest, load_case, read, require
from .search import analyze, binding, replay


def initial(data):
    s, ref, _ = load_case(data)
    return {
        "format": "nullbench-suite/1",
        "binding": binding(s, ref),
        "legacy": [t.to_dict() for t in s.legacy],
        "added": [],
    }


def advance(old, data):
    """Select a cheapest extension for the designs the current suite accepts."""
    s, ref, builds = load_case(data)
    require(old["binding"] == binding(s, ref), "different contract or reference")
    require(replay(data, old, ref)["verdict"] == "pass", "existing suite rejects the control")
    alive = {k: v for k, v in builds.items() if replay(data, old, v)["verdict"] == "pass"}
    if not alive:
        return old, []
    report = analyze({**data, "builds": alive})
    new = report["suite"]["added"]
    if not new:
        return old, []
    suite = {**old, "added": [*old["added"], *new]}
    targets = [k for k, r in report["builds"].items() if r["status"] == "counterexample"]
    require(targets and replay(data, suite, ref)["verdict"] == "pass", "extension control failed")
    require(
        all(replay(data, suite, alive[k])["verdict"] == "fail" for k in targets),
        "extension missed a failure",
    )
    return suite, sorted(targets)


def inspect(folder, *, expected=None, deep=False):
    folder = Path(folder)
    receipt = None
    count = 0
    if folder.exists():
        require(folder.is_dir() and not folder.is_symlink(), "history must be a directory")
        for path in sorted(folder.iterdir()):
            if path.name.startswith(".pending-"):
                continue
            count += 1
            require(
                path.name == f"{count:08d}.json" and path.is_file() and not path.is_symlink(),
                "invalid or missing generation",
            )
            current = read(path)
            require(
                current.keys()
                == {"id", "version", "parent", "generation", "data", "suite", "targets"}
                and current["version"] == 1,
                "bad receipt fields",
            )
            require(
                current["generation"] == count
                and current["parent"] == (receipt["id"] if receipt else None),
                "broken acceptance history",
            )
            require(
                current["id"] == digest({k: v for k, v in current.items() if k != "id"}),
                "damaged generation",
            )
            base = initial(current["data"])
            old = receipt["suite"] if receipt else base
            suite = current["suite"]
            require(
                base["binding"] == suite["binding"] == old["binding"]
                and base["legacy"] == suite["legacy"] == old["legacy"],
                "history switched contracts",
            )
            require(
                suite["added"][: len(old["added"])] == old["added"]
                and len(suite["added"]) > len(old["added"]),
                "regression deleted or duplicate generation",
            )
            data = current["data"]
            require(
                replay(data, suite, data["reference"])["verdict"] == "pass", "reference regression"
            )
            require(current["targets"], "empty confirmation")
            for name in current["targets"]:
                net = data["builds"][name]
                require(
                    replay(data, old, net)["verdict"] == "pass"
                    and replay(data, suite, net)["verdict"] == "fail",
                    "invalid regression history",
                )
            if deep:
                require(
                    advance(old, data) == (suite, current["targets"]), "regenerated suite mismatch"
                )
            receipt = current
    if expected is not None:
        require(receipt and expected == receipt["id"], "history does not match pinned head")
    return receipt


def strengthen(folder, data, expected=None):
    folder = Path(folder)
    last = inspect(folder, expected=expected, deep=True)
    old = last["suite"] if last else initial(data)
    suite, targets = advance(old, data)
    if not targets:
        return {"changed": False, "suite": old, "head": last["id"] if last else None}
    record = {
        "version": 1,
        "parent": last["id"] if last else None,
        "generation": last["generation"] + 1 if last else 1,
        "suite": suite,
        "targets": targets,
        "data": data,
    }
    record["id"] = digest(record)
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"{record['generation']:08d}.json"
    # A reader sees a whole generation or no generation. Only the writer
    # winning the hard-link race owns this generation number.
    fd, tmp = tempfile.mkstemp(prefix=".pending-", dir=folder)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(canonical(record) + "\n")
            f.flush()
            os.fsync(f.fileno())
        require(read(tmp) == record, "failed receipt readback")
        os.link(tmp, final)
        directory = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(tmp).unlink(missing_ok=True)
    saved = inspect(folder, expected=record["id"])
    return {"changed": True, "suite": saved["suite"], "targets": targets, "head": saved["id"]}
