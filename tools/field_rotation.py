"""Ask for an exact byte read on a held decision, then replay across all alignments."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_contrast as study
from tools import field_motion as m
from tools import field_next as designer
from tools.field_source import ROOT, frozen, lock, publish, sha
from tools.field_timing import BUNDLE, FULL, Bench, lane, load_frame, members, scans


def fingerprint():
    return frozen(
        "next",
        [
            "docs/FIELD-NEXT.md",
            "tools/field_next.py",
            "tools/field_rotation.py",
            "bench/field-contrast-lock.json",
            "output/field/contrast/discovery.json",
        ],
    )


def rotate(word, shift):
    if not shift:
        return word[:48]
    a = int.from_bytes(word[:49], "little")
    return ((a >> shift) & ((1 << 384) - 1)).to_bytes(48, "little")


def trial(lanes, channel, phase=0):
    words = [{k: rotate(r, phase) for k, r in capture.items()} for capture in lanes]
    data = {
        (q, j): [streams[k][j] for k in m.LANES]
        for q, streams in enumerate(words)
        for j in range(6)
    }
    base = m.analyze(data, lane(channel))
    answers = []
    while True:
        more = designer.follow(data, base, answers)
        if not more or more["status"] != "request":
            break
        req = more["next"]
        answers.append(dict(**req, value=words[req["setting"]][req["lane"]][req["offset"]]))
    return dict(
        bytes=base["bytes"],
        action=base["action"],
        extra=len(answers),
        follow=more,
        inputs=digest(answers),
    )


def compare(path):
    d = read(ROOT / "contrast/discovery.json")
    require(d["lock"] == lock(study.fingerprint(), "contrast"), "changed primary study")
    files = members(Bench("after", path).get(BUNDLE))
    index = {(c, z): b for c, z, b in scans(files, FULL) if z in (0, 65535)}
    results = {}
    for c in (12, 10, 8, 6):
        packets = [index[c, z] for z in (0, 65535)]
        original = d["cases"]["repaired"][str(c)]
        require(
            [sha(x) for x in packets] == original["source"] and study.trial(packets, c) == original,
            "different input",
        )
        lanes = [load_frame(raw)[0] for raw in packets]
        cases = [trial(lanes, c, i) for i in range(48)]
        stats = Counter()
        for row in cases:
            more = row["follow"]
            stats[more["status"] if more else row["action"]] += 1
        results[str(c)] = dict(
            first=cases[0],
            outcomes=dict(stats),
            rotations=digest(cases),
            bytes=sum(x["bytes"] for x in cases),
            additional=sum(x["extra"] for x in cases),
        )
    return dict(original=digest(d), channels=results)


def run(base, path, check):
    version = lock(fingerprint(), "next")
    result = dict(format="nullbench-return-extension/1", lock=version, **compare(path))
    publish(base / "contrast/extension.json", result, check)
    print(digest(result), flush=True)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--from-dir", type=Path)
    g.add_argument("--download", action="store_true")
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    run(ROOT, o.from_dir, o.check)
