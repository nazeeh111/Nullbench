"""Relative phase with simultaneous controls, and a conditional two-lane sensitivity check."""

from __future__ import annotations

import argparse
import gzip
import io
import re
from collections import Counter
from pathlib import Path

from nullbench.model import decode, digest, read, require
from tools import field_phase as frozen_phase
from tools.field_phase import PERIOD, STEPS, UNIT, wrap
from tools.field_source import ROOT, frozen, lock, publish, sha
from tools.field_timing import BUNDLE, FULL, SIZE, Bench, lane, members, scans
from tools.field_words import LANES

PAIR = (12, 13)
HALF = PERIOD * UNIT // 2
BYTE = [f"{i:08b}"[::-1].encode() for i in range(256)]
FORMAT = "nullbench-relative-phase/1"


def fingerprint():
    return frozen(
        "phasecheck",
        [
            "tools/field_phasecheck.py",
            "docs/FIELD-PHASECHECK.md",
            "output/field/phase/discovery.json",
            "bench/field-phase-lock.json",
        ],
    )


def independent(raw):
    """Read sample transitions as text, separate from the original packed bit planes."""
    bits = b"".join(map(BYTE.__getitem__, raw))
    out = []
    for pair in (b"01", b"10"):
        counts = Counter((m.start() + 1) % PERIOD for m in re.finditer(pair, bits))
        n = sum(counts.values())
        require(650 <= n <= 710, "unexpected edge population")
        # Unfold the entire cluster at its shortest covering arc, without picking a mode.
        origin = min(counts, key=lambda start: max((j - start) % PERIOD for j in counts))
        spread = max((j - origin) % PERIOD for j in counts)
        total = sum(((j - origin) % PERIOD) * c for j, c in counts.items())
        out.append(
            None if spread > 4 else (origin * UNIT + (total * UNIT + n // 2) // n) % (PERIOD * UNIT)
        )
    return tuple(out)


def sample(raw, required):
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        data = stream.read(3_000_001)
    require(len(data) <= 3_000_000, "oversize capture")
    dump = decode(data)
    rows = dump["channels"]
    require(tuple(c["logical"] for c in rows) == required, "unexpected phase channel set")
    start = rows[0]["start_sample"]
    meta = dump["metadata"]
    require(
        type(start) is int
        and type(meta["trigger_cycle"]) is int
        and start == 8 * meta["trigger_cycle"] - 456
        and not meta["trigger_sample_calibrated"]
        and not meta["reference_calibrated"]
        and dump["period_bins"] == 24,
        "unexpected sample origin",
    )
    edges = {}
    for r in rows:
        k = r["logical"]
        require(
            r["start_sample"] == start
            and r["valid"] is True
            and r["slot"] == 7
            and r["channel"] == 2 * (k - 8) + 1
            and len(r["words"]) == SIZE
            and all(type(x) is int and 0 <= x <= 255 for x in r["words"]),
            "invalid phase words",
        )
        words = bytes(r["words"])
        edges[k] = independent(words)
        require(edges[k] == frozen_phase.edges(words), "different edge phase")
    return start, edges


def step(changes):
    return (min(changes) >= 8000 or max(changes) <= -8000) and max(changes) - min(changes) <= 3000


def shift(values, q):
    return [wrap(d + q) for d in values]


def steady(controls, q):
    return sum(max(map(abs, shift(v, q))) <= 2000 for v in controls)


def identify(motion, controls):
    """Count every plausible offset, split at signed wraps and inclusive decision boundaries."""
    require(
        len(motion) == 4 and len(controls) == 6 and all(len(v) == 2 for v in controls),
        "missing controls",
    )
    cuts = {-HALF, HALF}
    for v in motion:
        cuts.update(wrap(t - v) for t in (-HALF, -7999, 8000))
    for pair in controls:
        for v in pair:
            cuts.update(wrap(t - v) for t in (-2000, 2001))
    ordered = sorted(cuts)
    support = admissible = 0
    for a, b in zip(ordered, ordered[1:]):
        if steady(controls, a) >= 5:
            admissible += b - a
            if step(shift(motion, a)):
                support += b - a
    verdict = (
        "inconsistent"
        if not admissible
        else "excluded"
        if not support
        else "forced"
        if support == admissible
        else "ambiguous"
    )
    return dict(admissible=admissible, support=support, verdict=verdict)


def decision(motion, controls, origin):
    adjusted = shift(motion, origin)
    info = dict(motion=motion, origin=origin, adjusted=adjusted, conditional_step=step(adjusted))
    if controls is None:
        return dict(**info, status="missing-controls")
    return dict(
        **info,
        status="full",
        controls=controls,
        steady=steady(controls, origin),
        **identify(motion, controls),
    )


def movement(a, b, c):
    start, x = a
    stop, y = b
    if any(None in v for d in [x, y] for v in d.values()):
        return dict(status="dispersed")
    delta = {k: [wrap(j - i) for i, j in zip(x[k], y[k], strict=True)] for k in x}
    i = lane(c)
    motion = delta.pop(i) + delta.pop(i + 1)
    return decision(motion, list(delta.values()) or None, wrap((stop - start) * UNIT))


def complete(files, prior):
    previous = {}
    original = []
    comparisons = []
    hashes = []
    for c, d, raw in scans(files, FULL):
        hashes.append(sha(raw))
        now = sample(raw, LANES)
        if c in previous:
            lower, past = previous[c]
            keys = dict(channel=c, start=lower, stop=d)
            old = frozen_phase.compare(past[1], now[1], c)
            original.append(dict(**keys, **old))
            comparisons.append(dict(**keys, uncorrected=old["status"], **movement(past, now, c)))
        previous[c] = (d, now)
    require(
        len(set(hashes)) == 404
        and len(comparisons) == 400
        and prior["source"] == digest(hashes)
        and prior["observations"] == digest(original),
        "different original decisions",
    )
    return comparisons, set(hashes)


def follow(files, seen):
    visits = []
    for run in range(3):
        past = None
        for i, code in enumerate(STEPS):
            blob = files[f"phase8-check/r{run}-i{i}-code{code}.json.gz"]
            require(sha(blob) not in seen, "reused capture")
            seen.add(sha(blob))
            now = sample(blob, PAIR)
            if past is not None:
                lo, hi = sorted([STEPS[i - 1], code])
                up = code == hi
                change = movement(past, now, 8) if up else movement(now, past, 8)
                visits.append(
                    dict(run=run, direction="up" if up else "down", start=lo, stop=hi, **change)
                )
            past = now
    return visits


def report(rows, visits):
    require(len(rows) == 400 and len(visits) == 18, "incomplete comparison")
    focus = next(x for x in rows if (x["channel"], x["start"], x["stop"]) == (8, 655, 1311))
    chosen = [x for x in visits if x["start"] == 655 and x["stop"] == 1311]
    require(
        len(chosen) == 6 and len({(x["run"], x["direction"]) for x in chosen}) == 6,
        "missing repeats",
    )
    return dict(
        full=len(rows),
        verified_lane_records=404 * 8 + 21 * 2,
        census=dict(Counter(r.get("verdict", "dispersed") for r in rows)),
        origin_outside=sum(r.get("steady", 0) < 5 for r in rows),
        observation_digest=digest(rows),
        focus=focus,
        exceptions=[
            r for r in rows if r["uncorrected"] != "no-step" or r.get("verdict") != "excluded"
        ],
        missing_controls=6,
        primary_unresolved=len(chosen),
        conditional_steps=sum(v.get("conditional_step", False) for v in chosen),
        repeats=visits,
    )


def run(base, path, check):
    stamp = lock(fingerprint(), "phasecheck")
    prior = read(base / "phase/discovery.json")
    raw = Bench("after", path).get(BUNDLE)
    require(
        prior["lock"] == lock(frozen_phase.fingerprint(), "phase") and prior["source"] == sha(raw),
        "changed primary source",
    )
    files = members(raw)
    rows, seen = complete(files, prior["table"])
    visits = follow(files, seen)
    result = dict(format=FORMAT, lock=stamp, discovery=digest(prior), table=report(rows, visits))
    publish(base / "phase/verification.json", result, check)
    print("phasecheck", digest(result), flush=True)
    return result


def audit():
    d = read(ROOT / "phase/discovery.json")
    v = read(ROOT / "phase/verification.json")
    require(
        v["format"] == FORMAT
        and d["lock"] == lock(frozen_phase.fingerprint(), "phase")
        and v["lock"] == lock(fingerprint(), "phasecheck")
        and v["discovery"] == digest(d),
        "unbound phase study",
    )
    t = v["table"]

    def key(r):
        return r["channel"], r["start"], r["stop"]

    original = {key(r): r for r in d["table"]["highlights"]}
    exceptions = {key(r): r for r in t["exceptions"]}
    require(
        len(exceptions) == len(t["exceptions"])
        and set(original) <= set(exceptions)
        and t["focus"] == exceptions[8, 655, 1311]
        and t["full"] == d["table"]["count"] == 400
        and t["verified_lane_records"] == 3274,
        "missing phase evidence",
    )
    for k, r in exceptions.items():
        if k in original:
            p = original[k]
            require(
                r["uncorrected"] == p["status"]
                and r["motion"] == sum(p["changes"], [])
                and [max(map(abs, a)) for a in r["controls"]] == p["controls"],
                "different recorded movement",
            )
        expected = decision(r["motion"], r["controls"], r["origin"])
        require(all(r.get(j) == val for j, val in expected.items()), "changed control verdict")
    counts = Counter(r["verdict"] for r in exceptions.values())
    counts["excluded"] += 400 - len(exceptions)
    require(dict(counts) == t["census"], "inconsistent control totals")
    for j, r in enumerate(t["repeats"]):
        i = j % 6
        require(
            r["run"] == j // 6
            and r["direction"] == ("up" if i < 3 else "down")
            and sorted(STEPS[i : i + 2]) == [r["start"], r["stop"]]
            and r
            == dict(
                run=r["run"],
                direction=r["direction"],
                start=r["start"],
                stop=r["stop"],
                **decision(r["motion"], None, r["origin"]),
            ),
            "invalid follow-up",
        )
    focus = [r for r in t["repeats"] if r["start"] == 655 and r["stop"] == 1311]
    require(
        len(t["repeats"]) == 18
        and t["missing_controls"] == t["primary_unresolved"] == len(focus) == 6
        and t["conditional_steps"] == sum(r["conditional_step"] for r in focus),
        "unexpected repeat resolution",
    )
    return t


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--download", action="store_true")
    src.add_argument("--from-dir", type=Path)
    o = p.parse_args()
    run(ROOT, o.from_dir, True)
    audit()


if __name__ == "__main__":
    main()
