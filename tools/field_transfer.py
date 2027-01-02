"""Reuse the exact stream policy on unseen runs, then commission a disjoint block."""

from __future__ import annotations

import argparse
import io
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_watch as watch
from tools.field_source import MAX, ROOT, Archive, frozen, lock, publish, sha

SIZES = {"first": 2156, "third": 6324}
BOUNDARY = {"first": 2156, "third": 4448}
AXES = {"first": 2, "third": 1}
TAG = "904f477114ddf67d31a09085d2d4c58abf6775112fb487f369af3d169d780b4b"


def fingerprint():
    return frozen(
        "transfer",
        [
            "bench/field-transfer.json",
            "bench/field-watch-lock.json",
            "docs/FIELD-TRANSFER.md",
            "tools/field_transfer.py",
            "output/field/ims/watch.json",
        ],
    )


def version():
    lock(watch.first.fingerprint(), "spin")
    lock(watch.fingerprint(), "watch")
    return lock(fingerprint(), "transfer")


class Additional(Archive):
    def __init__(self, source=None):
        data = read("bench/field-transfer.json")
        require(digest(data) == TAG, "different transfer archive")
        self.key = "transfer"
        self.entries = data["files"]
        self.url = (
            "https://raw.githubusercontent.com/" + data["source"] + "/" + data["revision"] + "/"
        )
        self.path = Path(source) if source is not None else None
        self.prefix = {Path(n).name: n for n in self.entries}
        require(
            len(self.prefix) == len(self.entries) == sum(SIZES.values())
            and all(0 < v["bytes"] <= MAX for v in self.entries.values()),
            "wrong transfer index",
        )
        self.names = {}
        for task, marker in (("first", "1st_test"), ("third", "3rd_test")):
            self.names[task] = sorted(
                k for k, n in self.prefix.items() if n.startswith("raw data/" + marker + "/")
            )
            require(len(self.names[task]) == SIZES[task], "wrong experiment size")
        require(
            self.names["third"][4447] == "2004.04.04.19.01.57"
            and self.names["first"][-1] == "2003.11.25.23.39.56",
            "changed documented end",
        )


def split(raw, axes):
    import numpy as np

    grid = np.loadtxt(io.BytesIO(raw), comments=None)
    require(
        axes in (1, 2) and grid.shape == (20480, axes * 4) and np.isfinite(grid).all(),
        "invalid transfer signal",
    )
    return tuple(grid.T[i::axes] for i in range(axes))


def confirm_ids(history, task):
    result = set()
    for record in history[task]:
        finding = record["confirmed"]
        if finding:
            index = finding["index"]
            require(index % 6 == 0, "unplanned decision")
            result.update(i for i in range(index + 1, index + 4) if i < SIZES[task])
    return sorted(result)


def targets(archive, stage, root):
    require(stage in ("discover", "verify"), "unknown stage")
    table = read(root / "transfer/discovery.json")["history"] if stage == "verify" else None
    return [
        archive.names[key][i]
        for key, n in SIZES.items()
        for i in (range(0, n, 6) if table is None else confirm_ids(table, key))
    ]


def stream(a, task, axis):
    keys = a.names[task]
    indices = range(0, len(keys), 6)
    for i, (name, blob) in zip(indices, a.stream([keys[j] for j in indices]), strict=True):
        require(name == keys[i], "reordered transfer")
        yield i, sha(blob), split(blob, AXES[task])[axis]


def propose(a):
    result = {}
    for task, num in AXES.items():
        result[task] = []
        for axis in range(num):
            history = watch.replay(stream(a, task, axis))
            require(
                [v["index"] for v in history["records"]] == list(range(0, SIZES[task], 6)),
                "missing transfer slots",
            )
            result[task].append(history)
            print(task, axis + 1, "scanned", len(history["records"]), flush=True)
    return result


def transfer_block(item, axis, samples, limit):
    decision = item["confirmed"]
    if decision is None:
        return dict(status="no-decision")
    trial = item["trials"][decision["trial"]]
    anchor = decision["index"]
    ms = trial["ms"]
    probe = trial["probe"]
    checks = []
    for i in range(anchor + 1, anchor + 4):
        if i >= limit:
            break
        require(i % 6 and i in samples, "missing post-decision block")
        token, waves = samples[i]
        checks.append(dict(file=token, index=i, counts=[watch.prefix(x, probe, ms) for x in waves]))
    repeated = []
    for j in range(len(samples[next(iter(samples))][1]) if samples else 0):
        repeated.append(
            len(checks) == 3 and watch.enough([r["counts"][j] for r in checks], probe["channel"])
        )
    return dict(
        status="complete" if len(checks) == 3 else "short",
        matches=bool(len(checks) == 3 and repeated[axis]),
        axes=repeated,
        checks=checks,
    )


def confirm(a, history):
    result = {}
    previous = {
        row["file"] for task in history.values() for axis in task for row in axis["records"]
    }
    require(
        len(previous) == sum(len(range(0, n, 6)) for n in SIZES.values()),
        "reused discovery capture",
    )
    for task, count in AXES.items():
        samples = {}
        for i in confirm_ids(history, task):
            blob = a.get(a.names[task][i])
            token = sha(blob)
            require(token not in previous, "replayed signal")
            previous.add(token)
            samples[i] = (token, split(blob, count))
        result[task] = [
            transfer_block(item, j, samples, SIZES[task]) for j, item in enumerate(history[task])
        ]
    return result


def run(root, path, stage, check):
    seal = version()
    a = Additional(path)
    folder = root / "transfer"
    target = folder / "discovery.json"
    if stage == "discover":
        item = dict(format="nullbench-field-cross/1", lock=seal, history=propose(a))
    else:
        d = read(target)
        require(
            d["lock"] == seal and d["format"] == "nullbench-field-cross/1", "wrong stream version"
        )
        item = dict(
            format="nullbench-field-cross-check/1",
            lock=seal,
            discovery=digest(d),
            blocks=confirm(a, d["history"]),
        )
        target = folder / "verification.json"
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
