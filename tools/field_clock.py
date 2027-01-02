"""Paderborn timebase correction. Keeps the original detector and decision rules intact."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_bearing as frozen_spin
from tools.field_bearing import (
    BAND,
    FIRST,
    KAT_BANDS,
    ORDER_KEYS,
    PRIMARY,
    RECHECK,
    REPEAT,
    TESTS,
    TRAIN,
    check_tone,
    consensus,
    grades,
    names,
)
from tools.field_mat import parse
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha


def fingerprint():
    return frozen(
        "clock", ["bench/field-spin-lock.json", "tools/field_clock.py", "docs/FIELD-CLOCK.md"]
    )


def version():
    return digest(
        dict(
            initial=lock(frozen_spin.fingerprint(), "spin"), correction=lock(fingerprint(), "clock")
        )
    )


def align(t, x):
    import numpy as np

    t = np.asarray(t)
    x = np.asarray(x)
    require(
        t.ndim == x.ndim == 1
        and 240000 <= len(t) == len(x) <= 300000
        and np.isfinite(t).all()
        and np.isfinite(x).all(),
        "incomplete acceleration",
    )
    dt = np.diff(t)
    require(
        abs(t[0]) < 0.001 and abs(t[-1] - 4) < 0.001 and np.min(dt) > 0 and np.max(dt) < 0.001,
        "invalid, short or interrupted sample clock",
    )
    return np.interp(np.arange(256000) / 64000, t, x)


def motor(raw, name):
    import numpy as np

    rows = parse(raw, name[:-4])
    clocks = {x["Raster"].data: x["Data"].vector() for x in rows["X"].data}
    channels = {x["Name"].data: x for x in rows["Y"].data}
    acc = channels["vibration_1"]
    require(
        acc["Raster"].data == "HostService" and channels["speed"]["Raster"].data == "Mech_4kHz",
        "different measurement path",
    )
    t = clocks["HostService"]
    signal = align(t, acc["Data"].vector())
    speed = channels["speed"]["Data"].vector()
    require(
        len(speed) == len(clocks["Mech_4kHz"])
        and 15000 < len(speed) < 17500
        and np.isfinite(speed).all(),
        "invalid speed record",
    )
    rps = float(np.median(speed)) / 60
    require(14 <= rps <= 26, "outside the Paderborn speed domain")
    return dict(signal=signal, rps=rps, count=len(t))


def recordings(archive, condition, indices):
    targets = [(f"{condition}_{k}_{i}.mat", k, i) for k in names(archive) for i in indices]
    for (name, k, i), (measured, raw) in zip(
        targets, archive.stream([p[0] for p in targets]), strict=True
    ):
        require(measured == name, "different target")
        d = motor(raw, name)
        yield (
            k,
            dict(
                file=sha(raw),
                run=i,
                raw_samples=d["count"],
                **grades(d["signal"], 64000, d["rps"], True),
            ),
            d,
        )


def propose(archive):
    table = {n: [] for n in names(archive)}
    for u, row, _ in recordings(archive, FIRST, TRAIN):
        table[u].append(row)
    return {
        u: dict(readings=rows, predicted={k: consensus(rows, k, PRIMARY) for k in ORDER_KEYS})
        for u, rows in table.items()
    }


def compare(proposal, measured):
    result = {}
    for u, states in measured.items():
        rows = {}
        for k in ORDER_KEYS:
            pred = proposal[u]["predicted"][k]
            matched = []
            verified = []
            for state in TESTS:
                obs = states[state]
                c = consensus(obs, k, RECHECK)
                if (
                    c["declared"]
                    and abs(c["order_ppm"] - pred["order_ppm"]) <= BAND
                    and pred["declared"]
                ):
                    matched.append(state)
                    if sum(x["check"][k]["above_6db"] >= 2 for x in obs) >= 3:
                        verified.append(state)
            rows[k] = dict(
                recovered=matched,
                verified=verified,
                speed_transfer=TESTS[0] in matched,
                independent_speed=TESTS[0] in verified,
            )
        result[u] = dict(measured=states, comparisons=rows)
    return result


def check(archive, proposal):
    measured = {u: {k: [] for k in TESTS} for u in names(archive)}
    seen = {r["file"] for v in proposal.values() for r in v["readings"]}
    for condition in TESTS:
        for u, row, d in recordings(archive, condition, REPEAT):
            require(row["file"] not in seen, "duplicate capture")
            seen.add(row["file"])
            valid = {}
            for k in ORDER_KEYS:
                pred = proposal[u]["predicted"][k]
                if not pred["declared"]:
                    continue
                hz = d["rps"] * pred["order_ppm"] / 1e6
                original = [v["lines"][k] for v in proposal[u]["readings"]]
                band = max(
                    range(len(KAT_BANDS)),
                    key=lambda b: sum(y["score_mdb"] for y in original if y["carrier"] == b),
                )
                alternate = check_tone(d["signal"], 64000, hz, KAT_BANDS[band])
                valid[k] = dict(carrier=band, frequency_millihz=round(hz * 1000), **alternate)
            measured[u][condition].append(dict(**row, check=valid))
    return compare(proposal, measured)


def run(base, path, mode, replay):
    tag = version()
    archive = Archive("pader", path)
    folder = base / "pader"
    dest = folder / "discovery.json"
    if mode == "discover":
        record = dict(
            format="nullbench-spin-search/2", lock=tag, task="pader", prediction=propose(archive)
        )
        publish(dest, record, replay)
    else:
        start = read(dest)
        require(start["lock"] == tag and start["task"] == "pader", "wrong prediction table")
        result = check(archive, start["prediction"])
        record = dict(
            format="nullbench-spin-check/2",
            lock=tag,
            discovery=digest(start),
            task="pader",
            result=result,
        )
        publish(folder / "verification.json", record, replay)
    print(mode, digest(record), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--from-dir", type=Path)
    g.add_argument("--download", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.out, a.from_dir, a.stage, a.check)


if __name__ == "__main__":
    main()
