"""Aggregate and independently regrade finite-waveform simulation records."""

from __future__ import annotations

import argparse
import gzip
import math
from collections import Counter, defaultdict
from pathlib import Path

from nullbench.model import canonical, decision, decode, digest, read, require, voltage
from nullbench.storage import put_once
from tools.transient import (
    BASE,
    CACHE,
    HERO,
    SETTING,
    deck,
    families,
    fit,
    full_record,
    identifier,
    jobs,
    signature,
)


def measurements(cache):
    records = {}
    raw = {}
    for job in jobs():
        name = identifier(job)
        info = read(cache / (name + ".json"))
        row = info["result"]
        require(
            info["id"] == digest(row) and info["request"] == row["deck"],
            "simulation receipt damaged",
        )
        require(name not in records, "duplicate experiment")
        records[name] = row
        if full_record(job):
            raw[name] = (cache / (name + ".bin")).read_bytes()
    return read(cache / "engine.json"), records, raw


def load(root):
    records = {}
    with gzip.open(root / "readings.jsonl.gz", "rt", encoding="utf-8") as lines:
        for text in lines:
            record = decode(text)
            k = record["name"]
            require(k not in records, "duplicate dynamic record")
            records[k] = record["row"]
    return (
        read(root / "engine.json"),
        records,
        {p.stem: p.read_bytes() for p in (root / "raw").glob("*.bin")},
    )


def validate(records, raw):
    jobs_seen = set()
    retained = set()
    for job in jobs():
        family, variant, net, setting = job
        ident = identifier(job)
        row = records[ident]
        require(
            ident not in jobs_seen
            and (family, variant, setting["hz"]) == (row["family"], row["variant"], row["hz"]),
            "job mismatch",
        )
        jobs_seen.add(ident)
        stimulus, t0, step = deck(net, setting)
        require(row["deck"] == signature(stimulus.encode()), "deck changed")
        require(row["measurement"]["status"] in ("ok", "rejected"), "measurement status missing")
        result = row["measurement"]
        if result["status"] == "ok":
            require(
                math.isclose(
                    result["gain"], math.hypot(result["real"], result["imag"]), abs_tol=2e-12
                )
                and 0.012 <= result["input_v"] <= 0.16
                and result["output_v"] < 0.8
                and result["drift"] < 0.008,
                "internally inconsistent trace",
            )
            require(
                result["in_residual"] <= 0.025 * result["input_v"] + 1e-11
                and result["out_residual"]
                <= 0.025 * max(result["output_v"], 0.25 * result["input_v"]) + 1e-11,
                "trace residual limit",
            )
        else:
            require(bool(result.get("reason")), "no rejection reason")
        if full_record(job):
            buf = raw[ident]
            require(signature(buf) == row["samples"], "damaged raw samples")
            recomputed = fit(buf, setting)
            require(
                recomputed.keys() == result.keys()
                and all(
                    (
                        math.isclose(v, result[k], abs_tol=2e-12, rel_tol=1e-11)
                        if isinstance(v, float)
                        else v == result[k]
                    )
                    for k, v in recomputed.items()
                ),
                "raw sample fit changed",
            )
            retained.add(ident)
    require(
        set(raw) == retained and len(raw) == 3 and set(records) == jobs_seen,
        "incomplete simulation grid",
    )


def state(spec, t, row):
    reading = row["measurement"]
    if reading["status"] != "ok":
        return "rejected"
    gain = reading["gain"]
    band = spec.band(t.hz)
    verdict = decision(band, gain, spec.recipe(t.recipe).guard)
    if verdict == "fail":
        return "low" if gain < band.minimum else "high"
    return verdict


def summarize(engine, records, raw):
    require(
        engine["protocol_sha256"] == signature(SETTING.read_bytes()), "different transient protocol"
    )
    validate(records, raw)
    totals = defaultdict(Counter)
    matched = Counter()
    causes = Counter(
        r["measurement"]["reason"]
        for r in records.values()
        if r["measurement"]["status"] == "rejected"
    )
    cases = {}
    worst = False
    largest = 0
    for s, ref, nets, requests in families():
        rows = {}

        def look(name, t):
            key = f"{s.name}-{name}-{t.hz}"
            return records[key]

        def grade(name, t):
            return state(s, t, look(name, t))

        for name, options in requests.items():
            legacy = [grade(name, t) for t in s.legacy]
            control = [grade("reference", t) for t in s.legacy]
            result = {}
            for policy, t in options.items():
                expected = abs(voltage(nets[name], t.hz))
                b = s.band(t.hz)
                require(
                    decision(b, expected, s.recipe(t.recipe).guard) == "fail",
                    "not a model counterexample",
                )
                direction = "low" if expected < b.minimum else "high"
                status = grade(name, t)
                actual = look(name, t)["measurement"].get("gain")
                if actual is not None and abs(expected - actual) > largest:
                    largest = abs(expected - actual)
                    worst = [s.name, name, t.to_dict()]
                ctl = grade("reference", t)
                if any(x != "pass" for x in [*control, ctl]):
                    outcome = "reference_blocked"
                elif any(x != "pass" for x in legacy):
                    outcome = "original_blocked"
                elif status == direction:
                    outcome = "verified"
                elif status in ("high", "low"):
                    outcome = "opposite"
                else:
                    outcome = status
                result[policy] = dict(
                    tone=t.to_dict(),
                    model=round(expected, 10),
                    direction=direction,
                    measured=actual,
                    verdict=status,
                    control=ctl,
                    outcome=outcome,
                )
                if policy != "blind":
                    totals[policy][outcome] += 1
            if "bounded" in result:
                matched[result["nominal"]["outcome"] + " -> " + result["bounded"]["outcome"]] += 1
            rows[name] = dict(candidate_original=legacy, control_original=control, probes=result)
        cases[s.name] = rows
    require(
        sum(totals["nominal"].values()) == 355 and sum(totals["bounded"].values()) == 341,
        "trial counts",
    )
    return dict(
        format="nullbench-transient-audit/1",
        source="ngspice transient, synthetic one-record screen",
        settings=len(records),
        frequencies_reused_when_identical=True,
        retained_pairs=len(raw),
        records_id=digest(records),
        engine=engine,
        totals={k: dict(v) for k, v in totals.items()},
        matched_outcomes=dict(matched),
        rejection_reasons=dict(causes),
        largest_abs_difference=round(largest, 10),
        worst_setting=worst,
        cases=cases,
    )


def publish(cache, root):
    engine, records, raw = measurements(cache)
    result = summarize(engine, records, raw)
    rows = "".join(canonical(dict(name=n, row=r)) + "\n" for n, r in sorted(records.items()))
    put_once(root / "engine.json", (canonical(engine) + "\n").encode())
    put_once(root / "readings.jsonl.gz", gzip.compress(rows.encode(), compresslevel=9, mtime=0))
    for name, content in raw.items():
        put_once(root / "raw" / (name + ".bin"), content)
    put_once(root / "summary.json", (canonical(result) + "\n").encode())
    info = load(root)
    require(info == (engine, records, raw), "incomplete transient export")
    return result


def verify(root=BASE):
    result = summarize(*load(root))
    require(read(root / "summary.json") == result, "transient audit mismatch")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=BASE)
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--check", action="store_true")
    p.add_argument("--compare", type=Path, help="compare outcome labels against another solver run")
    args = p.parse_args()
    result = verify(args.out) if args.check else publish(args.cache, args.out)
    print(canonical({k: v for k, v in result.items() if k != "cases"}))
    print(result["cases"]["ridge"][HERO])
    if args.compare:
        other = verify(args.compare)
        for key, rows in result["cases"].items():
            for name, item in rows.items():
                alt = other["cases"][key][name]
                require(
                    all(item[a] == alt[a] for a in ("control_original", "candidate_original")),
                    "different eligibility",
                )
                for policy, row in item["probes"].items():
                    tested = alt["probes"][policy]
                    require(
                        all(
                            row[k] == tested[k]
                            for k in ("tone", "direction", "verdict", "control", "outcome")
                        ),
                        f"changed outcome {key} {name} {policy}",
                    )
        print("Every probe outcome matched.")


if __name__ == "__main__":
    main()
