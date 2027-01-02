"""One prespecified fresh block after disagreement between two real transducers."""

from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_twin as twin
from tools.field_source import ROOT, frozen, lock, publish
from tools.field_transfer import Additional


def fingerprint():
    return frozen(
        "reserve",
        [
            "tools/field_reserve.py",
            "docs/FIELD-RESERVE.md",
            "bench/field-twin-lock.json",
            "output/field/twin/discovery.json",
            "output/field/twin/verification.json",
        ],
    )


def version():
    twin.version()
    return lock(fingerprint(), "reserve")


def offers(rows, target):
    result = []
    for pair in combinations([j for j in range(1, 5) if j != target], 2):
        # Twenty times the residual after multiplying the target by 4/5.
        value = min(
            16 * r[target - 1][0] - max(30000000, 25 * max(r[i - 1][1] for i in pair)) for r in rows
        )
        result.append(dict(controls=list(pair), clearance=value))
    return result


def original():
    data = read(ROOT / "twin/discovery.json")["decisions"]
    grades = read(ROOT / "twin/verification.json")["checks"]
    return data, grades


def request(records, first):
    rows = [v for v in records if v["index"] > first["anchor"] + 3]
    for i in range(2, len(rows)):
        window = rows[i - 2 : i + 1]
        if any(
            z["clearance"] > 0 for z in offers([x["bounds"] for x in window], first["position"])
        ):
            return window
    return None


def design(a, old):
    data, results = old
    proposals = []
    for p, score in zip(data["proposals"], results, strict=True):
        require(p["position"] == score["position"], "wrong channel")
        if score["confirmed"] or len(score["trials"]) != 3:
            continue
        window = request(data["records"], p)
        if window is None:
            continue
        signals = []
        for ref, (i, token, (x, _)) in zip(
            window, twin.streams(a, [r["index"] for r in window]), strict=True
        ):
            require(i == ref["index"] and token == ref["file"], "changed history")
            signals.append(x)
        menu = []
        for n in twin.LENGTHS:
            channels = [twin.bounds(twin.ranges(x, n), n, data["calibration"][0]) for x in signals]
            table = offers(channels, p["position"])
            menu.append(dict(samples=n, bounds=channels, offers=table))
            win = next((v for v in table if v["clearance"] > 0), None)
            if win is not None:
                proposals.append(
                    dict(
                        position=p["position"],
                        anchor=window[-1]["index"],
                        controls=win["controls"],
                        samples=n,
                        menu=menu,
                    )
                )
                break
        else:
            raise ValueError("missing full-record match")
    return proposals


def targets(stage, folder):
    if stage == "discover":
        return []
    proposals = read(folder / "reserve/discovery.json")["proposals"]
    indices = sorted({n for p in proposals for n in twin.following(p["anchor"])})
    require(
        not set(indices).intersection(twin.SCHEDULE)
        and all(n % 6 for n in indices)
        and not set(indices).intersection(twin.targets("verify", ROOT)),
        "reused verification",
    )
    return indices


def run(folder, path, stage, check):
    seal = version()
    a = Additional(path)
    target = folder / "reserve" / "discovery.json"
    data, scores = original()
    if stage == "discover":
        item = dict(
            format="nullbench-field-reserve/1", lock=seal, proposals=design(a, (data, scores))
        )
    else:
        d = read(target)
        require(d["lock"] == seal, "changed proposal")
        previous = data["records"] + [r for score in scores for r in score["trials"]]
        issued = dict(proposals=d["proposals"], records=previous, calibration=data["calibration"])
        result = twin.confirm(a, issued, targets(stage, folder))
        item = dict(
            format="nullbench-field-reserve-check/1", lock=seal, discovery=digest(d), checks=result
        )
        target = folder / "reserve" / "verification.json"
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
