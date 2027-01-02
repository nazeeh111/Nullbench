"""Fixed impact search and separate, physically recorded confirmation.

Predictions are saved without any inspection label. The source adapters
map files to runs. Only acceleration and rotational speed reach detect().
"""

from __future__ import annotations

import argparse
from pathlib import Path
from statistics import median

from nullbench.model import digest, read, require
from tools.field_lines import IMS_BANDS, KAT_BANDS, ROLLER, check_tone, detect
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha
from tools.field_spin import motor, stand

FIRST = "N15_M07_F10"
TESTS = ("N09_M07_F10", "N15_M07_F04", "N15_M01_F10")
TRAIN = (3, 9, 15, 20)
REPEAT = (1, 3, 9, 15, 20)
ORDER_KEYS = ("outer", "inner")
FIRST_SAMPLE = 1
DISCOVERY = tuple(range(FIRST_SAMPLE, 981, 10))
PRIMARY = 13000
BAND = 18000
RECHECK = 11000


def fingerprint():
    return frozen(
        "spin",
        [
            "bench/field-pader.json",
            "bench/field-ims.json",
            "tools/field_lines.py",
            "tools/field_spin.py",
            "tools/field_mat.py",
            "tools/field_bearing.py",
            "docs/FIELD-SPIN-PROTOCOL.md",
        ],
    )


def grades(signal, rate, revs, kind):
    import numpy as np

    grades = detect(signal, rate, revs, kind)
    return dict(
        speed_millihz=round(revs * 1000), rms_micro=round(float(np.std(signal)) * 1e6), lines=grades
    )


def center(values):
    return round(median(values))


def consensus(records, key, cutoff):
    group = [v["lines"][key] for v in records]
    strong = [v for v in group if v["score_mdb"] >= cutoff]
    peak = center([v["order_ppm"] for v in strong or group])
    matches = sum(abs(v["order_ppm"] - peak) <= BAND for v in strong)
    return dict(
        score_mdb=center([v["score_mdb"] for v in group]),
        order_ppm=peak,
        hits=matches,
        declared=matches > len(group) // 2,
    )


def names(archive):
    units = sorted({k.split("_")[3] for k in archive.prefix})
    require(len(units) == 7, "unexpected population")
    return units


def acquire(archive, condition, units, indices):
    items = [(f"{condition}_{u}_{i}.mat", u, i) for u in units for i in indices]
    for (name, u, i), (observed, raw) in zip(
        items, archive.stream([v[0] for v in items]), strict=True
    ):
        require(observed == name, "wrong recording")
        data = motor(raw, name)
        require(14 <= data["rps"] <= 26, "unexpected shaft speed")
        yield u, i, data, sha(raw)


def propose_motor(archive):
    units = names(archive)
    table = {k: [] for k in units}
    for u, i, d, sig in acquire(archive, FIRST, units, TRAIN):
        data = grades(d["signal"][:256000], 64000, d["rps"], True)
        table[u].append(dict(file=sig, run=i, **data))
    rows = {}
    for u, signals in table.items():
        rows[u] = dict(
            readings=signals, predicted={k: consensus(signals, k, PRIMARY) for k in ORDER_KEYS}
        )
    return rows


def check_motor(archive, proposal):
    """Measure new load states, including a 40% speed reduction."""
    units = names(archive)
    labels = {u: {k: [] for k in TESTS} for u in units}
    identities = {v["file"] for row in proposal.values() for v in row["readings"]}
    for condition in TESTS:
        for u, i, d, sig in acquire(archive, condition, units, REPEAT):
            require(sig not in identities, "reused motor test")
            identities.add(sig)
            values = d["signal"][:256000]
            measures = grades(values, 64000, d["rps"], True)
            independent = {}
            for k in ORDER_KEYS:
                entry = proposal[u]["predicted"][k]
                if not entry["declared"]:
                    continue
                f = d["rps"] * entry["order_ppm"] / 1e6
                # Choose the carrier on the original records alone.
                group = [obs["lines"][k] for obs in proposal[u]["readings"]]
                band = max(
                    range(len(KAT_BANDS)),
                    key=lambda b: sum(y["score_mdb"] for y in group if y["carrier"] == b),
                )
                direct = check_tone(values, 64000, f, KAT_BANDS[band])
                independent[k] = dict(carrier=band, frequency_millihz=round(f * 1000), **direct)
            labels[u][condition].append(dict(file=sig, run=i, **measures, check=independent))
    result = {}
    for u, states in labels.items():
        outcomes = {}
        for k in ORDER_KEYS:
            pred = proposal[u]["predicted"][k]
            verified = []
            matched = []
            for state, obs in states.items():
                c = consensus(obs, k, RECHECK)
                if (
                    c["declared"]
                    and abs(c["order_ppm"] - pred["order_ppm"]) <= BAND
                    and pred["declared"]
                ):
                    matched.append(state)
                    if sum(x["check"][k]["above_6db"] >= 2 for x in obs) >= 3:
                        verified.append(state)
            outcomes[k] = dict(
                recovered=matched,
                verified=verified,
                speed_transfer=TESTS[0] in matched,
                independent_speed=TESTS[0] in verified,
            )
        result[u] = dict(measured=states, comparisons=outcomes)
    return result


def ims_sweep(archive, intervals):
    keys = sorted(archive.prefix)
    require(len(keys) == 984, "expected the complete source file index")
    for i, (name, raw) in zip(intervals, archive.stream([keys[v] for v in intervals]), strict=True):
        require(name == keys[i], "wrong bearing test interval")
        yield i, sha(raw), stand(raw)


def classify(timeline):
    """Compare each combination with its own early recordings, then rank persistent increases."""
    outcomes = []
    for channel in range(4):
        for key in ROLLER:
            values = [row["channels"][channel]["lines"][key] for row in timeline]
            baseline = center([v["score_mdb"] for v in values[:10]])
            threshold = max(PRIMARY, baseline + 4500)
            candidates = []
            for i in range(12, len(timeline)):
                block = values[i - 2 : i + 1]
                score = center([v["score_mdb"] for v in block])
                center_hz = center([v["hz_milli"] for v in block])
                agreement = sum(
                    v["score_mdb"] >= threshold and abs(v["hz_milli"] - center_hz) <= 1900
                    for v in block
                )
                if score >= threshold and agreement >= 2:
                    carrier = max(
                        range(len(IMS_BANDS)),
                        key=lambda b: sum(v["score_mdb"] for v in block if v["carrier"] == b),
                    )
                    candidates.append(
                        dict(
                            index=timeline[i]["index"],
                            hz_milli=center_hz,
                            score_mdb=score,
                            carrier=carrier,
                            increase_mdb=score - baseline,
                        )
                    )
            outcomes.append(
                dict(
                    channel=channel + 1,
                    family=key,
                    threshold_mdb=threshold,
                    baseline_mdb=baseline,
                    hits=len(candidates),
                    first=candidates[0] if candidates else None,
                    peak=max(candidates, key=lambda v: v["increase_mdb"], default=None),
                )
            )
    valid = [v for v in outcomes if v["peak"] is not None]
    # An isolated block is a lead, never a positive identification.
    match = max(
        (v for v in valid if v["hits"] >= 2),
        key=lambda v: (v["peak"]["increase_mdb"], v["hits"]),
        default=None,
    )
    return dict(conditions=outcomes, choice=match)


def propose_stand(archive):
    rows = []
    for index, token, signals in ims_sweep(archive, DISCOVERY):
        rows.append(
            dict(
                index=index,
                file=token,
                channels=[grades(x, 20480, 2000 / 60, False) for x in signals],
            )
        )
    return dict(readings=rows, **classify(rows))


def confirm_stand(archive, proposal):
    pick = proposal["choice"]
    if not pick:
        return dict(status="abstained", tests=[])
    seen = {v["file"] for v in proposal["readings"]}
    results = {}
    for label in ("first", "peak"):
        alert = pick[label]
        start = alert["index"]
        frequency = alert["hz_milli"] / 1000
        lane = pick["channel"] - 1
        records = []
        for i, sig, waves in ims_sweep(archive, [start + 1, start + 2, start + 3]):
            require(sig not in seen and i not in DISCOVERY, "repeated signal")
            # The two windows can coincide. Record the shared frames, never pool them.
            direct = [check_tone(v, 20480, frequency, IMS_BANDS[alert["carrier"]]) for v in waves]
            resp = grades(waves[lane], 20480, 2000 / 60, False)
            family = resp["lines"][pick["family"]]
            ok = (
                family["score_mdb"] >= RECHECK
                and abs(family["hz_milli"] - alert["hz_milli"]) <= 1900
            )
            records.append(
                dict(
                    index=i,
                    file=sig,
                    check=direct,
                    repeat=family,
                    spectral=ok,
                    verifies=ok and direct[lane]["above_6db"] >= 2,
                )
            )
        results[label] = dict(
            probe=alert,
            observations=records,
            repeated=sum(r["spectral"] for r in records) >= 2,
            checked=sum(r["verifies"] for r in records) >= 2,
        )
    return dict(status="measured", channel=pick["channel"], family=pick["family"], tests=results)


def run(task, root, path, stage, check):
    version = lock(fingerprint(), "spin")
    archive = Archive(task, path)
    directory = Path(root) / task
    discovery = directory / "discovery.json"
    if stage == "discover":
        prediction = (propose_stand if task == "ims" else propose_motor)(archive)
        record = dict(
            format="nullbench-spin-search/1", lock=version, task=task, prediction=prediction
        )
        publish(discovery, record, check)
        print(task, "frozen predictions", digest(record))
    else:
        rec = read(discovery)
        require(rec["lock"] == version and rec["task"] == task, "unexpected prediction source")
        result = (confirm_stand if task == "ims" else check_motor)(archive, rec["prediction"])
        out = dict(
            format="nullbench-spin-check/1",
            lock=version,
            discovery=digest(rec),
            task=task,
            result=result,
        )
        publish(directory / "verification.json", out, check)
        print(task, "replay", digest(out))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", choices=("pader", "ims"))
    p.add_argument("stage", choices=("discover", "verify"))
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-dir", type=Path)
    source.add_argument("--download", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.archive, a.out, a.from_dir, a.stage, a.check)


if __name__ == "__main__":
    main()
