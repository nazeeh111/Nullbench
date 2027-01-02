"""A causal, one-confirmation replay on recordings withheld from the initial IMS analysis."""

from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_bearing as first
from tools.field_bearing import DISCOVERY, center, ims_sweep
from tools.field_lines import IMS_BANDS, ROLLER, check_tone
from tools.field_source import ROOT, Archive, frozen, lock, publish

FS = 20480
LENGTHS = (125, 250, 500, 1000)
WARM = 36


def fingerprint():
    return frozen(
        "watch",
        [
            "docs/FIELD-WATCH.md",
            "tools/field_watch.py",
            "bench/field-spin-lock.json",
            "output/field/ims/discovery.json",
            "output/field/ims/verification.json",
        ],
    )


def schedule():
    first_search = read(ROOT / "ims" / "discovery.json")
    tests = read(ROOT / "ims" / "verification.json")
    require(tests["discovery"] == digest(first_search), "unbound previous analysis")
    used = {0, *DISCOVERY}
    for group in tests["result"]["tests"].values():
        used.update(r["index"] for r in group["observations"])
    require(len(used) == 105, "different earlier exposure")
    return [i for i in range(984) if i not in used]


def baseline(rows):
    require(len(rows) == WARM, "incomplete calibration")
    return [
        dict(
            rms_micro=center([r[j]["rms_micro"] for r in rows]),
            scores={k: center([r[j]["lines"][k]["score_mdb"] for r in rows]) for k in ROLLER},
        )
        for j in range(4)
    ]


def choose(history, base):
    require(len(history) == 3, "wrong history")
    proposals = []
    for family in ROLLER:
        by_channel = [[row[j]["lines"][family] for row in history] for j in range(4)]
        changes = [
            center([v["score_mdb"] for v in lines]) - b["scores"][family]
            for lines, b in zip(by_channel, base, strict=True)
        ]
        for j, lines in enumerate(by_channel):
            hz = center([v["hz_milli"] for v in lines])
            threshold = max(13000, base[j]["scores"][family] + 4500)
            strong = [
                v for v in lines if v["score_mdb"] >= threshold and abs(v["hz_milli"] - hz) <= 1900
            ]
            if not any(
                abs(a["hz_milli"] - b["hz_milli"]) <= 1900 for a, b in combinations(strong, 2)
            ):
                continue
            spatial = changes[j] - max(x for i, x in enumerate(changes) if i != j)
            if spatial < 3000:
                continue
            band = max(
                range(len(IMS_BANDS)),
                key=lambda b: sum(v["score_mdb"] for v in lines if v["carrier"] == b),
            )
            proposals.append(
                dict(
                    channel=j + 1,
                    family=family,
                    hz_milli=hz,
                    carrier=band,
                    increase_mdb=changes[j],
                    spatial_mdb=spatial,
                )
            )
    best = max([p["increase_mdb"] for p in proposals], default=None)
    winners = [p for p in proposals if p["increase_mdb"] == best]
    return winners[0] if len(winners) == 1 else None


def proof(counts, channel):
    require(
        len(counts) == 4 and 1 <= channel <= 4 and all(0 <= n <= 7 for n in counts),
        "invalid line counts",
    )
    own = counts[channel - 1]
    return own >= 4 and own >= 2 + max(n for i, n in enumerate(counts, 1) if i != channel)


def prefix(waves, probe, ms):
    require(ms in LENGTHS and len(waves) == 4, "unknown experiment")
    size = FS * ms // 1000
    result = []
    for channel in waves:
        require(len(channel) >= size, "short prefix")
        x = channel[:size]
        result.append(
            check_tone(x, FS, probe["hz_milli"] / 1000, IMS_BANDS[probe["carrier"]])["above_6db"]
        )
    return result


def enough(block, channel):
    require(len(block) == 3, "incomplete exposure")
    return sum(proof(row, channel) for row in block) >= 2


def design(history, probe):
    witnesses = []
    for length in LENGTHS:
        counts = [prefix(waves, probe, length) for waves in history]
        passed = enough(counts, probe["channel"])
        witnesses.append(dict(ms=length, counts=counts, passes=passed))
        if passed:
            return length, witnesses
    return None, witnesses


def level_alarm(window, base):
    return [
        j + 1 for j in range(4) if sum(2 * r[j] >= 3 * base[j]["rms_micro"] for r in window) >= 2
    ]


def replay(stream):
    import numpy as np

    observations = []
    calibration = []
    base = None
    window = []
    history = []
    tests = []
    pending = None
    fixed = None
    alarm = None
    seen = set()
    for index, token, waves in stream:
        require(
            (not observations or index > observations[-1]["index"]) and token not in seen,
            "duplicate or reordered capture",
        )
        seen.add(token)
        levels = [round(float(np.std(x)) * 1e6) for x in waves]
        require(len(levels) == 4 and min(levels) > 0, "bad channel")
        row = dict(index=index, file=token, rms_micro=levels)
        observations.append(row)
        if base is None:
            calibration.append([first.grades(x, FS, 2000 / 60, False) for x in waves])
            if len(calibration) == WARM:
                base = baseline(calibration)
            continue
        window = (window + [levels])[-3:]
        if len(window) == 3 and alarm is None:
            channels = level_alarm(window, base)
            if channels:
                alarm = dict(index=index, channels=channels)
        if fixed is not None:
            continue
        if pending is not None:
            raw = prefix(waves, pending["probe"], pending["ms"])
            pending["checks"].append(dict(index=index, counts=raw))
            if len(pending["checks"]) == 3:
                passed = enough(
                    [v["counts"] for v in pending["checks"]], pending["probe"]["channel"]
                )
                pending["status"] = "confirmed" if passed else "miss"
                if passed:
                    fixed = dict(index=index, trial=len(tests) - 1)
                pending = None
            continue
        features = [first.grades(x, FS, 2000 / 60, False) for x in waves]
        history = (history + [(index, features, waves)])[-3:]
        if len(history) < 3:
            continue
        probe = choose([v[1] for v in history], base)
        if probe is None:
            continue
        ms, witnesses = design([v[2] for v in history], probe)
        item = dict(
            source=[v[0] for v in history],
            probe=probe,
            ms=ms,
            menu=witnesses,
            checks=[],
            status="short" if ms else "abstained",
        )
        tests.append(item)
        if ms:
            pending = item
            history = []
    require(base is not None, "insufficient calibration")
    return dict(
        calibration=base, records=observations, trials=tests, confirmed=fixed, level_alarm=alarm
    )


def run(root, path, check=False):
    version = lock(fingerprint(), "watch")
    lock(first.fingerprint(), "spin")
    archive = Archive("ims", path)
    intervals = schedule()
    r = replay(ims_sweep(archive, intervals))
    require([v["index"] for v in r["records"]] == intervals, "incomplete stream")
    record = dict(format="nullbench-field-watch/1", lock=version, result=r)
    publish(root / "ims" / "watch.json", record, check)
    print("watch", digest(record), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-dir", type=Path)
    source.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    opts = p.parse_args()
    run(opts.root, opts.from_dir, opts.check)


if __name__ == "__main__":
    main()
