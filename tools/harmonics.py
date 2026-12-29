"""Check a pair of previously captured WaveForms CSVs. No instrument access."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from nullbench.model import canonical, digest, read, require
from nullbench.nonlinear import BASE, LIMITS, comparison
from nullbench.storage import put_once
from tools.diode_data import measurements, parse

PLAN = Path("instruments/harmonics.json")


def plan():
    return dict(
        format="nullbench-paired-scope/1",
        purpose="waveform substitution at one documented setting",
        mode="read_only",
        instrument="Digilent Analog Discovery 3, WaveForms scope export",
        input=dict(type="Sine", frequency_hz=100, peak_v=1, offset_v=0),
        observed=dict(
            channel=1,
            unit="V",
            time="s",
            samples=32768,
            minimum_periods=10,
            minimum_samples_per_period=32,
            range_mv_per_div=[200, 500],
            sample_mode="Average",
        ),
        reference="known-good earlier capture under the same drive and fixture",
        legacy=["fundamental_level_ratio"],
        added=["harmonic_ratio_vector_distance"],
        windows="first and last five periods",
        harmonics=[2, 3, 4, 5, 6, 7],
        limits=LIMITS,
        extra_waveforms=0,
        boundary="a paired file comparison, operator must verify the fixture and drive",
    )


def assess(reference, candidate):
    require(reference["signal_id"] != candidate["signal_id"], "same response supplied twice")
    control = comparison(reference, reference, control=True)
    require(control["decision"] == "pass", "unstable reference")
    result = comparison(reference, candidate)
    prior = result["level"]
    old = "pass" if prior == "pass" else "uncertain" if prior == "uncertain" else "fail"
    return dict(
        before=old,
        after=result["decision"],
        control=control,
        newly_caught=old == "pass" and result["decision"] == "fail",
        measurement=result,
    )


def acquire_file(path):
    path = Path(path)
    require(path.is_file() and 0 < path.stat().st_size <= 4_000_000, "unexpected file size")
    body = path.read_bytes()
    meta, t, y = parse(body, "input/" + BASE + "/scope.csv")
    return dict(
        **meta,
        status="valid",
        sha256=hashlib.sha256(body).hexdigest(),
        windows=measurements(t, y, meta["frequency_hz"]),
    )


def compare(a, b, proposal, dest=None):
    require(canonical(proposal) == canonical(plan()), "unsupported or modified file test")
    ref = acquire_file(a)
    candidate = acquire_file(b)
    outcome = assess(ref, candidate)
    record = dict(
        format="nullbench-harmonics/1",
        evidence="user-supplied files, provenance unverified",
        plan_id=digest(proposal),
        reference=ref,
        candidate=candidate,
        comparison=outcome,
    )
    receipt = {"id": digest(record), "record": record}
    if dest:
        put_once(Path(dest), (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode())
        require(read(dest) == receipt, "stored harmonic receipt changed")
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference", type=Path)
    p.add_argument("candidate", type=Path)
    p.add_argument("--plan", type=Path, default=PLAN)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    result = compare(a.reference, a.candidate, read(a.plan), a.out)
    facts = result["record"]["comparison"]
    print(canonical(dict(id=result["id"], **facts)))
    return {"pass": 0, "fail": 1, "uncertain": 3}[facts["after"]]


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        ArithmeticError,
        StopIteration,
    ) as e:
        print(f"Scope comparison stopped. {e}", file=sys.stderr)
        raise SystemExit(2)
