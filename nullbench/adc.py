"""Retrospective two-level experiment on recorded PWM-to-ADC ramps.

Medians are stored as twice their value, so all decisions and the offset
calibration below are exact integer operations.
"""

from __future__ import annotations

import gzip
from pathlib import Path

from .model import decode, digest, require

STEP = 48
MINIMUM = 2
GUARD = 0.5
BASE = (2048, 8192, 16384, 24576, 30720)
DOMAIN = range(128, 32640 - STEP)
TRAIN = ("rp2040adc1", "rp2040adc2")
HOLD = ("rp2040adc3", "rp2040adc4", "rp2040adc5")
CONTROL = tuple(f"rp2350adc{i}" for i in range(1, 6))


def reduce12(row):
    require(
        len(row) == 12 and all(type(x) is int and 0 <= x <= 4095 for x in row),
        "expected twelve raw 12-bit samples",
    )

    def twice(six):
        a = sorted(six)
        return a[2] + a[3]

    return [twice(row[:6]), twice(row[6:])]


def read_adc(root):
    root = Path(root)
    manifest = decode((root / "manifest.json").read_text())
    sweeps = {}
    for name in (*TRAIN, *HOLD, *CONTROL):
        payload = decode(gzip.decompress((root / (name + ".json.gz")).read_bytes()))
        require(
            digest(payload) == manifest["captures"][name]["reduction_sha256"],
            "corrupt ADC evidence",
        )
        require(
            len(payload["groups"]) == 32768
            and len(payload["histogram"]) == 4096
            and sum(payload["histogram"]) == 32768 * 12,
            "incomplete ADC record",
        )
        require(
            all(
                len(x) == 2 and all(type(v) is int and 0 <= v <= 8190 for v in x)
                for x in payload["groups"]
            ),
            "invalid ADC reduction",
        )
        sweeps[name] = payload
    return sweeps


def shift(groups):
    # One ADC code corresponds to eight PWM duty ticks in the ideal transfer.
    return BASE[0] - 2 * sum(groups[BASE[0]])


def change(a, b):
    return [(b[i] - a[i]) / 2 for i in (0, 1)]


def classify(differences):
    if max(differences) + GUARD < MINIMUM:
        return "fail"
    if min(differences) - GUARD >= MINIMUM:
        return "pass"
    return "uncertain"


def probe(groups, x):
    require(x in DOMAIN, "pair outside the interior duty range")
    diff = change(groups[x], groups[x + STEP])
    return {"duty": [x, x + STEP], "delta": diff, "decision": classify(diff)}


def islands(indices):
    runs = []
    for x in sorted(indices):
        if runs and x == runs[-1][1] + 1:
            runs[-1][1] = x
        else:
            runs.append([x, x])
    return runs


def discover(training):
    """No chip erratum numbers, held-out measurements or controls enter this search."""
    common = None
    for payload in training:
        groups = payload["groups"]
        require(all(probe(groups, x)["decision"] == "pass" for x in BASE), "legacy did not pass")
        drift = shift(groups)
        failures = {
            i - drift for i in DOMAIN if classify(change(groups[i], groups[i + STEP])) == "fail"
        }
        common = failures if common is None else common & failures
    runs = islands(common)
    require(runs, "no common witness")
    # Rank first by additional acquisitions, then by tolerance to offset errors.
    used = {i + delta for i in BASE for delta in (0, STEP)}

    def price(k):
        return max(
            len({k + shift(p["groups"]), k + shift(p["groups"]) + STEP} - used) for p in training
        )

    ranked = sorted(
        common,
        key=lambda k: (
            price(k),
            -min(k - a if k - a < b - k else b - k for a, b in runs if a <= k <= b),
            k,
        ),
    )
    return {
        "type": "adc-pair/1",
        "legacy_starts": list(BASE),
        "advance": STEP,
        "min_delta": MINIMUM,
        "guard": GUARD,
        "normalized_start": ranked[0],
        "extra_settings": price(ranked[0]),
        "cheaper_decisive": sum(price(k) < price(ranked[0]) for k in common),
        "common_starts": len(common),
        "intervals": runs,
    }


def replay_adc(sweeps):
    policy = discover([sweeps[id] for id in TRAIN])
    k = policy["normalized_start"]
    records = {}
    for name, payload in sweeps.items():
        groups = payload["groups"]
        offset = shift(groups)
        old = [probe(groups, i) for i in BASE]
        new = probe(groups, k + offset)
        verdicts = [classify(change(groups[i], groups[i + STEP])) for i in DOMAIN]
        hist = payload["histogram"]
        peaks = sorted((h, i) for i, h in enumerate(hist) if 64 <= i < 4032)[-4:]
        transitions = [
            {"last_code": i, "next_code": i + 1, "occupancy": h}
            for h, i in sorted(peaks, key=lambda p: p[1])
        ]
        records[name] = {
            "split": "discovery" if name in TRAIN else "transfer" if name in HOLD else "comparison",
            "legacy": old,
            "offset": offset,
            "added": new,
            "unadjusted": probe(groups, k + shift(sweeps[TRAIN[0]]["groups"])),
            "failures": verdicts.count("fail"),
            "ambiguous": verdicts.count("uncertain"),
            "largest_bins": transitions,
        }
    return {
        "format": "nullbench-archive-adc/1",
        "policy": policy,
        "records": records,
        "domain_pairs": len(DOMAIN),
        "conversions": 12 * 32768 * len(sweeps),
        "observed_transition_codes": sorted(
            set.intersection(
                *(
                    {b["next_code"] for b in item["largest_bins"]}
                    for n, item in records.items()
                    if n in TRAIN + HOLD
                )
            )
        ),
        "legacy_pass": sum(
            all(x["decision"] == "pass" for x in v["legacy"]) for v in records.values()
        ),
        "transfer_hits": sum(records[n]["added"]["decision"] == "fail" for n in HOLD),
        "comparison_pass": sum(records[n]["added"]["decision"] == "pass" for n in CONTROL),
        "one_lab": True,
        "evidence": "archived PWM ramp rows, retrospective application contract",
    }


def check_policy(policy):
    require(
        policy["type"] == "adc-pair/1"
        and policy["advance"] == STEP
        and policy["legacy_starts"] == list(BASE)
        and policy["guard"] == GUARD
        and policy["min_delta"] == MINIMUM
        and type(policy["normalized_start"]) is int
        and policy["normalized_start"] in DOMAIN,
        "unsupported ADC regression",
    )


def acquire_pair(exchange, pause, policy, serial):
    """Instrument sequence for the cited Pico jig firmware, on an open port.

    The operator must establish the unpowered fixture and serial identity.
    No auto-discovery or arbitrary serial commands are possible here.
    """
    require(
        isinstance(serial, str) and serial.isalnum() and 8 <= len(serial) <= 48,
        "expected board serial",
    )
    check_policy(policy)
    require(exchange("n").strip() == serial, "Pico identity mismatch")
    readings = {}

    def set_duty(d):
        require(type(d) is int and 0 <= d < 32768, "illegal duty")
        require(exchange(f"p {d}").strip() == f"Set PWM duty:{d:5d}", "duty not acknowledged")

    def readpoint(d):
        if d not in readings:
            set_duty(d)
            pause(0.045)
            values = list(map(int, exchange("a 12").strip().split(",")))
            reduce12(values)
            require(
                min(values) > 0 and max(values) < 4095 and max(values) - min(values) <= 24,
                "clipped or unstable samples",
            )
            readings[d] = values
        return reduce12(readings[d])

    def run(x):
        require(x in DOMAIN, "pair outside interior")
        diff = change(readpoint(x), readpoint(x + STEP))
        return {"duty": [x, x + STEP], "delta": diff, "decision": classify(diff)}

    try:
        set_duty(BASE[0])
        pause(1)
        legacy = [run(i) for i in BASE]
        added = None
        if all(x["decision"] == "pass" for x in legacy):
            dr = BASE[0] - 2 * sum(readpoint(BASE[0]))
            added = run(policy["normalized_start"] + dr)
        return {
            "serial": serial,
            "legacy": legacy,
            "added": added,
            "raw": {str(k): v for k, v in readings.items()},
        }
    finally:
        set_duty(0)
