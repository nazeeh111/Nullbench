"""Declarative, strictly bounded test plans. No user-supplied SCPI is executed."""

from __future__ import annotations

import math
from dataclasses import asdict

from .model import Spec, Tone, decimation, digest, load_case, require
from .search import binding, replay

N = 16384
FS = 125_000_000
PEAK_V = 0.075
TARGET = "Red Pitaya STEMlab 125-14 (original), SCPI"
PROFILE = "rp125-passive-v1"


def acquisition(spec, t):
    h = t.hz
    d = decimation(h)
    r = spec.recipe(t.recipe)
    # Include two buffers and host communication headroom in each burst.
    burst = spec.settle_cycles + math.ceil(2 * N * d * h / FS) + math.ceil(0.25 * h)
    require(burst <= 50000 and burst / h <= 2, "burst outside bounded profile")
    return {
        **spec.describe(t),
        "decimation": d,
        "records": r.records,
        "settle_s": spec.settle_cycles / h,
        "burst_cycles": burst,
        "buffer_s": N * d / FS,
        "peak_v": PEAK_V,
        "samples": N,
    }


def compile_plan(data, suite=None, *, witness=None, adaptive=False):
    s, ref, _ = load_case(data)
    require(sum([suite is not None, witness is not None, adaptive]) == 1, "choose one plan mode")
    if suite is not None:
        require(replay(data, suite, ref)["verdict"] == "pass", "bad reference")
        tests = [*s.legacy, *(Tone(**t) for t in suite["added"])]
        mode = "regression"
    elif witness is not None:
        tests = [*s.legacy, witness]
        mode = "counterexample"
    else:
        tests = list(s.legacy)
        mode = "adaptive"
    require(len(set(tests)) == len(tests), "duplicate test")
    p = {
        "format": "nullbench-plan/1",
        "profile": PROFILE,
        "instrument": TARGET,
        "mode": mode,
        "binding": binding(s, ref),
        "spec": asdict(s),
        "fixed": [acquisition(s, t) for t in tests],
    }
    p["id"] = digest(p)
    return p


def compile_search(data, suite, *, max_calls=None):
    """Discover only after measuring every installed expectation on this DUT."""
    from .agent import MAX_CALLS
    from .rp import MAX_RECORDS

    fixed = compile_plan(data, suite)
    s, _ = verify_plan(fixed)
    limit = min(
        MAX_CALLS,
        (MAX_RECORDS - sum(x["records"] for x in fixed["fixed"]))
        // max(r.records for r in s.recipes),
    )
    require(limit > 0, "no room for an adaptive measurement after all installed checks")
    if max_calls is None:
        max_calls = limit
    require(
        type(max_calls) is int and 1 <= max_calls <= limit, "adaptive budget exceeds recorder limit"
    )
    fixed.pop("id")
    fixed.update(
        format="nullbench-plan/2", mode="adaptive", prior_id=digest(suite), max_calls=max_calls
    )
    fixed["id"] = digest(fixed)
    verify_plan(fixed)
    return fixed


def verify_plan(p):
    from .agent import MAX_CALLS

    layered = p.get("format") == "nullbench-plan/2"
    fields = {"id", "format", "profile", "instrument", "mode", "binding", "spec", "fixed"}
    if layered:
        fields.update(("prior_id", "max_calls"))
    require(
        p.keys() == fields and p["format"] in ("nullbench-plan/1", "nullbench-plan/2"), "bad plan"
    )
    require(p["id"] == digest({k: v for k, v in p.items() if k != "id"}), "modified plan")
    require(
        p["instrument"] == TARGET
        and p["profile"] == PROFILE
        and p["mode"] in ("regression", "counterexample", "adaptive"),
        "unsupported instrument or mode",
    )
    s = Spec.parse(p["spec"])
    tests = [Tone(x["hz"], x["recipe"]) for x in p["fixed"]]
    require(
        len(set(tests)) == len(tests) and tests[: len(s.legacy)] == list(s.legacy),
        "plan missing base tests or duplicated tone",
    )
    require(
        all(digest(x) == digest(acquisition(s, t)) for x, t in zip(p["fixed"], tests)),
        "unsupported or modified instrument parameters",
    )
    additional = len(tests) - len(s.legacy)
    require(
        (p["mode"] == "adaptive" and (layered or additional == 0))
        or (p["mode"] == "counterexample" and additional == 1)
        or p["mode"] == "regression",
        "wrong fixed test count",
    )
    if layered:
        expected = dict(
            format="nullbench-suite/1",
            binding=p["binding"],
            legacy=[t.to_dict() for t in s.legacy],
            added=[t.to_dict() for t in tests[len(s.legacy) :]],
        )
        require(
            p["mode"] == "adaptive"
            and type(p["max_calls"]) is int
            and 1 <= p["max_calls"] <= MAX_CALLS
            and p["prior_id"] == digest(expected),
            "different installed suite or search budget",
        )
        from .rp import MAX_RECORDS

        require(
            sum(x["records"] for x in p["fixed"])
            + p["max_calls"] * max(r.records for r in s.recipes)
            <= MAX_RECORDS,
            "installed suite leaves insufficient capture budget",
        )
    return s, tests


def configuration(p):
    """Per-record writes, valid only on an idle, exclusively reserved bench."""
    return [
        "GEN:RST",
        "ACQ:RST",
        "ACQ:DATA:FORMAT ASCII",
        "ACQ:DATA:UNITS VOLTS",
        "ACQ:SOUR1:GAIN LV",
        "ACQ:SOUR2:GAIN LV",
        f"ACQ:DEC:Factor {p['decimation']}",
        "ACQ:TRIG:DLY 0",
        "SOUR1:FUNC SINE",
        "SOUR1:VOLT:OFFS 0",
        f"SOUR1:VOLT {PEAK_V}",
        f"SOUR1:FREQ:FIX {p['hz']}",
        "SOUR1:TRIG:SOUR INT",
        "SOUR1:BURS:STAT BURST",
        "SOUR1:BURS:NOR 1",
        f"SOUR1:BURS:NCYC {p['burst_cycles']}",
        "SOUR1:BURS:INITValue 0",
        "SOUR1:BURS:LASTValue 0",
    ]
