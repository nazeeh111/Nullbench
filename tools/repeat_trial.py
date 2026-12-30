"""Stress-test stable regression selection at noisy acceptance boundaries."""

from __future__ import annotations

import argparse
import hashlib
import tempfile
from collections import Counter
from pathlib import Path

from nullbench.model import (
    Spec,
    Tone,
    canonical,
    decision,
    digest,
    read,
    require,
    voltage,
)
from nullbench.storage import put_once
from tools import audit
from tools.next_probe import context
from tools.precision_trial import bridges
from tools.repeatability import certificate, preferred, verify
from tools.trace_audit import external, toolchain, verify_points
from tools.trace_cases import STUDY_SEED, issue, parents
from tools.trace_io import json_bytes
from tools.trace_trial import cases, choose_rows, protocol

SEED = 3478831
LIMIT = 24
FILES = ("docs/REPEAT-PROTOCOL.md", "tools/repeatability.py", "tools/repeat_trial.py")
LOCK = Path("bench/repeat-lock.json")
ROOT = Path("output/trace/repeat")


def fingerprint():
    return dict(
        format="nullbench-repeat-protocol/1",
        seed=SEED,
        original=protocol(),
        files={f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in FILES},
    )


def lock():
    known = read(LOCK)
    require(fingerprint() == known, "repeat method changed")
    return digest(known)


def marginal(parent, truth):
    d = issue(parent, truth["net"], 0.012, SEED)
    s = Spec.parse(parent["spec"])
    g = s.recipe("fine").guard
    for delta in range(4001):
        for direction in (1, -1):
            h = truth["center"] + direction * delta
            if not any(b.lo <= h <= b.hi for b in s.bands):
                continue
            b = s.band(h)
            z = voltage(truth["net"], h)
            loss = -b.margin(abs(z))
            if not 1.05 * g <= loss <= 1.85 * g:
                continue
            sign = 1 if abs(z) > b.maximum else -1
            observed = z * (1 + sign * 0.30 * g / abs(z))
            row = dict(
                hz=h,
                recipe="fine",
                real=round(observed.real, 10),
                imag=round(observed.imag, 10),
                radius=g,
            )
            require(abs(z - complex(row["real"], row["imag"])) <= g, "measurement beyond guard")
            d["readings"].append(row)
            require(
                context(d)[3][-1][-1] == "fail"
                and decision(b, abs(z) - sign * g, g) == "uncertain",
                "unexpected boundary outcome",
            )
            return d
    return None


def numerical(binary, data, r):
    """Stamp all rounded witnesses independently. Test every frequency as a possible minimum."""
    from copy import deepcopy

    s, ref, installed, *_ = context(data)
    spec = deepcopy(data["spec"])
    for rec in spec["recipes"]:
        rec["guard"] *= 2
    n = len(ref)
    models = {
        f"model{k}": w["example"][:n] + list(reversed(w["example"][n:]))
        for k, w in enumerate(r["cuts"])
    }
    if not models:
        return dict(evaluations=0, minimum_us=None, differences=0, compared=False)
    values = audit.sweep(binary, dict(reference=ref, builds=models, spec=spec))
    least = None
    differences = 0
    for rec in s.recipes:
        key = rec.name
        blocked = {v.hz for v in installed if v.recipe == key}
        for band in s.bands:
            size = band.hi - band.lo + 1

            def mark(runs):
                mask = bytearray(size)
                for a, b in runs:
                    low, high = max(band.lo, a), min(band.hi, b)
                    if low <= high:
                        mask[low - band.lo : high - band.lo + 1] = b"\1" * (high - low + 1)
                return int.from_bytes(mask, "little")

            components = {}
            for model, table in values.items():
                verdict = "pass" if model == "reference" else "fail"
                components[model] = mark([(a, b) for a, b, q in table[key] if q == verdict])
            usable = components["reference"]
            for i, row in enumerate(r["cuts"]):
                genuine = components["reference"] & components[f"model{i}"]
                estimated = mark(row["forced"][key])
                differences += (genuine ^ estimated).bit_count()
                usable &= genuine
            for h in blocked:
                if band.lo <= h <= band.hi:
                    usable &= ~(1 << (8 * (h - band.lo)))
            if usable:
                h = band.lo + (usable.bit_length() - 1) // 8
                amount = audit.price(spec, h, key)
                least = min(least, amount) if least is not None else amount
    return dict(
        evaluations=s.size * len(values),
        minimum_us=least,
        differences=differences,
        compared=True,
        agrees=least == r["floor_us"],
    )


def experiment(parent, truth, exe, binary):
    row = dict(
        format="nullbench-repeat-test/1",
        protocol=lock(),
        case=digest([parent, truth]),
        graph=parent["graph"],
    )
    if truth.get("unavailable"):
        return dict(**row, status="unavailable")
    data = marginal(parent, truth)
    if data is None:
        return dict(**row, status="no_boundary")
    result = certificate(data, LIMIT)
    verify(data, result)
    choose_rows(data, truth)
    verify_points(data, result)
    s, ref, installed, *_ = context(data)
    tests = set(installed)
    before = result["observed"]
    tests.add(Tone(before["hz"], before["recipe"]))
    tests.add(Tone(truth["center"], "quick"))
    after = preferred(result)
    check = None
    if after:
        t = Tone(after["hz"], after["recipe"])
        tests.add(t)
        g = s.recipe(t.recipe).guard
        b = s.band(t.hz)
        v = abs(voltage(truth["net"], t.hz))
        u = abs(voltage(ref, t.hz))
        sign = 1 if v > b.maximum else -1
        require(
            decision(b, v - sign * g, g) == "fail" and decision(b, u, 2 * g) == "pass",
            "adverse replay failed",
        )
        check = dict(gain=v, control=u, adverse=v - sign * g, grade="fail")
    ac = external(exe, {"healthy": (ref, tests), "dut": (truth["net"], tests)})
    price = numerical(binary, data, result)
    return dict(
        **row,
        status=result["status"],
        input_id=digest(data),
        proof=digest(result),
        first=before,
        selected=after,
        adverse_check=check,
        original_adverse="uncertain",
        witnesses=len(result["cuts"]),
        numeric=price,
        external=ac,
    )


def candidates():
    for p, t in cases(SEED):
        if t["kind"] != "reference":
            yield p["id"] + "-" + t["kind"], p, t


def aggregate(root, write=False):
    previous = {p["graph"] for x in (STUDY_SEED, 8031964) for p in parents(x)}
    previous.update(p["graph"] for p in bridges())
    values = {}
    for tag, p, t in candidates():
        q = read(root / (tag + ".json"))
        require(
            q["case"] == digest([p, t]) and q["graph"] == p["graph"] and q["protocol"] == lock(),
            "wrong repeat trial",
        )
        values[tag] = q
        if q["status"] in ("unavailable", "no_boundary"):
            require(t.get("unavailable") or marginal(p, t) is None, "missing trial")
            continue
        data = marginal(p, t)
        require(
            q["input_id"] == digest(data) and q["original_adverse"] == "uncertain",
            "wrong marginal test",
        )
        if q["selected"]:
            s = Spec.parse(p["spec"])
            h = q["selected"]["hz"]
            guard = s.recipe(q["selected"]["recipe"]).guard
            require(
                decision(s.band(h), abs(voltage(t["net"], h)), 2 * guard) == "fail"
                and decision(s.band(h), abs(voltage(p["reference"], h)), 2 * guard) == "pass",
                "changed repeat result",
            )
    rows = [v for v in values.values() if "input_id" in v]
    selected = [v for v in rows if v["selected"]]
    graphs = {q["graph"] for q in values.values()}
    summary = dict(
        format="nullbench-repeat-trial/1",
        protocol=lock(),
        records=digest(values),
        networks=len(graphs),
        overlap=len(graphs & previous),
        cases=len(values),
        status=dict(Counter(v["status"] for v in values.values())),
        boundary_cases=len(rows),
        first_robust=0,
        robust=len(selected),
        ac_points=sum(r["external"]["points"] for r in rows),
        grid_evaluations=sum(r["numeric"]["evaluations"] for r in rows),
        discrepancies=sum(r["numeric"]["differences"] for r in rows),
        price_differences=sum(r["numeric"].get("agrees") is False for r in rows),
        compared=sum(r["numeric"]["compared"] for r in rows),
        initial_us=sum(r["first"]["cost_us"] for r in selected),
        revised_us=sum(r["selected"]["cost_us"] for r in selected),
    )
    if write:
        put_once(root / "summary.json", json_bytes(summary))
    require(read(root / "summary.json") == summary, "repeat summary changed")
    print(canonical(summary))
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--example", metavar="CASE")
    p.add_argument("--summary", action="store_true")
    p.add_argument("--ngspice")
    p.add_argument("--boards", nargs="+")
    a = p.parse_args()
    lock()
    if a.example:
        for key, parent, truth in candidates():
            if a.example == key and not truth.get("unavailable"):
                data = marginal(parent, truth)
                require(data is not None, "unavailable")
                print(canonical(data))
                return
        p.error("no such example")
    elif a.ngspice:
        Path(".work").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as dest:
            binary = toolchain(dest)
            for key, parent, truth in candidates():
                if a.boards and parent["id"] not in a.boards:
                    continue
                q = experiment(parent, truth, a.ngspice, binary)
                put_once(a.out / (key + ".json"), json_bytes(q))
                print(key, q["status"], q.get("numeric", {}).get("differences"), flush=True)
    else:
        require(not a.boards, "boards apply to simulation")
        aggregate(a.out, a.summary)


if __name__ == "__main__":
    main()
