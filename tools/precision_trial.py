"""Hold out bridge topologies and test the value of calibrated measurements."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import math
from collections import Counter
from pathlib import Path

from nullbench.forest import Response, atlas
from nullbench.model import Spec, Tone, canonical, digest, read, require, voltage
from nullbench.storage import put_once
from tools.evaluate import topology
from tools.precision import optimize, resize, verify
from tools.trace_audit import external
from tools.trace_cases import (
    LEGACY,
    PILOT,
    STUDY_SEED,
    issue,
    modifications,
    observe,
    parents,
    rng,
)
from tools.trace_io import json_bytes
from tools.trace_trial import choose_rows, evaluate_reading, protocol

TARGET = 0.0003
INITIAL = 0.012
SEED = 558017
ROOT = Path("output/trace/precision")
LOCK = Path("bench/precision-lock.json")
FILES = ["docs/PRECISION-PROTOCOL.md", "tools/precision_trial.py", "tools/precision.py"]


def fingerprint():
    return dict(
        format="nullbench-precision-protocol/1",
        initial=protocol(),
        seed=SEED,
        files={f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in FILES},
    )


def lock():
    value = read(LOCK)
    require(fingerprint() == value, "calibration trial changed")
    return digest(value)


def bridges():
    known = {topology(read(f)["reference"]) for f in Path("bench/specs").glob("*/*.json")}
    known.update(p["graph"] for p in itertools.islice(parents(PILOT), 3))
    known.update(p["graph"] for p in parents(STUDY_SEED))
    for i in range(8):
        g = rng(SEED, "bridge", i)
        r = g.randint(100, 215)
        v = g.randint(135, 360)
        c = g.randint(60, 1400) * 1e-12
        net = [
            ["R1", "in", "x", r],
            ["R2", "x", "out", v],
            ["R3", "in", "y", r if i < 4 else r + 43],
            ["R4", "y", "out", v if i < 4 else v + 71],
            ["R5", "out", "0", g.randint(170, 560)],
            ["R6", "x", "y", g.randint(350, 3300)],
            ["R99", "out", "0", 1000000],
            ["C99", "out", "0", 4e-11],
        ]
        if i % 4 in (0, 2):
            net.extend([["C1", "x", "0", c], ["C2", "y", "0", c]])
        if i % 4 in (1, 2):
            net.extend([["C3", "in", "x", c], ["C4", "in", "y", c]])
        if i % 4 == 3:
            net.extend([["L1", "x", "w", 0.0006], ["R7", "w", "y", 380], ["C5", "in", "out", c]])
        if i >= 4:
            net.append(["C6", "y", "out", c / 3])
        g.shuffle(net)
        code = topology(net)
        require(code not in known, "bridge overlaps earlier graph")
        known.add(code)
        bands = []
        for label, lo, hi in [("a", 900, 9700), ("b", 11700, 39900)]:
            probes = [abs(voltage(net, round(lo + (hi - lo) * k / 80))) for k in range(81)]
            bands.append(
                dict(
                    label=label,
                    lo=lo,
                    hi=hi,
                    minimum=math.floor((min(probes) - 0.063) * 1000) / 1000,
                    maximum=math.ceil((max(probes) + 0.069) * 1000) / 1000,
                )
            )
        spec = dict(
            name="bridge",
            title="Loaded bridge",
            bands=bands,
            recipes=[
                dict(name="quick", records=2, guard=0.012),
                dict(name="fine", records=6, guard=0.004),
            ],
            fixed_us=20000,
            transfer_us=30000,
            settle_cycles=80,
            legacy=[dict(hz=h, recipe="quick") for h in LEGACY],
        )
        require(
            all(
                q == "pass"
                for rr in atlas(Spec.parse(spec), Response.from_net(net))["ranges"].values()
                for a, b, q in rr
            ),
            "reference does not pass the full grid",
        )
        yield dict(id=f"bridge{i + 1}", reference=net, graph=code, spec=spec)


def inputs():
    for parent in bridges():
        yield parent, dict(kind="reference", net=parent["reference"])
        for kind in ("link", "series"):
            yield parent, modifications(parent, SEED, kind)


def release(parent, truth):
    data = issue(parent, truth["net"], TARGET, SEED)
    for row in data["readings"]:
        row["radius"] = INITIAL
    return data


def score(parent, truth, executable):
    meta = dict(protocol=lock(), case=digest([parent, truth]), kind=truth["kind"], verified=False)
    if truth.get("unavailable"):
        return dict(**meta, status="unavailable")
    data = release(parent, truth)
    s = Spec.parse(data["spec"])
    result = optimize(data, TARGET)
    audit = verify(data, result)
    best = result["best"]
    meta.update(
        input_id=digest(data),
        answer=digest(result),
        status=result["status"],
        best=best,
        steps=len(result["steps"]),
        audit=audit,
    )
    require(audit["exhaustive"] is True, "independent lower bound comparison missing")
    tones = set(s.legacy)
    if "center" in truth:
        tones.add(Tone(truth["center"], "quick"))
    errors = [
        abs(voltage(truth["net"], r["hz"]) - complex(r["real"], r["imag"]))
        for r in data["readings"]
    ]
    require(max(errors) <= TARGET, "invalid calibrated observations")
    meta["worst"] = round(max(errors), 12)
    accurate = resize(data, TARGET, best["indices"] if best else [])
    choose_rows(accurate, truth)
    if best:
        t = Tone(**best["tone"])
        tones.add(t)
        g = s.recipe(t.recipe).guard
        value = observe(parent, truth["net"], t, g, SEED + 1)
        healthy = observe(parent, parent["reference"], t, g, SEED + 1)
        require(
            evaluate_reading(s, truth["net"], t, value) == "fail"
            and evaluate_reading(s, parent["reference"], t, healthy) == "pass",
            "withheld test failed",
        )
        require(truth["kind"] != "reference", "control alarm")
        meta["verified"] = True
    meta["ac"] = external(
        executable, {"control": (parent["reference"], tones), "dut": (truth["net"], tones)}
    )
    return meta


def aggregate(path, write=False):
    records = {}
    for parent, truth in inputs():
        key = parent["id"] + "-" + truth["kind"]
        r = read(path / (key + ".json"))
        require(
            r["case"] == digest([parent, truth])
            and r["protocol"] == lock()
            and r["kind"] == truth["kind"],
            "case or protocol changed",
        )
        if r["status"] != "unavailable":
            require(
                r["input_id"] == digest(release(parent, truth))
                and r["worst"] <= TARGET
                and r["audit"]["exhaustive"] is True
                and r["verified"] == bool(r["best"])
                and r["ac"]["points"] >= 14
                and not (r["verified"] and r["kind"] == "reference"),
                "missing check or control alarm",
            )
        records[key] = r

    def counts(rows):
        return dict(
            cases=len(rows),
            status=dict(Counter(row["status"] for row in rows)),
            verified=sum(row["verified"] for row in rows),
            tight_rows=dict(Counter(str(row["best"]["count"]) for row in rows if row.get("best"))),
        )

    a = dict(
        format="nullbench-precision-trial/1",
        lock=lock(),
        records=digest(records),
        controls=counts([v for v in records.values() if v["kind"] == "reference"]),
        modified=counts([v for v in records.values() if v["kind"] != "reference"]),
        ac_points=sum(v.get("ac", {}).get("points", 0) for v in records.values()),
    )
    if write:
        put_once(path / "summary.json", json_bytes(a))
    require(read(path / "summary.json") == a, "different calibration trial")
    print(canonical(a))
    return a


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--ngspice")
    p.add_argument("--boards", nargs="+", choices=[f"bridge{i + 1}" for i in range(8)])
    p.add_argument("--summary", action="store_true")
    p.add_argument("--example", nargs=2, metavar=("BRIDGE", "KIND"))
    a = p.parse_args()
    lock()
    if a.example:
        for parent, truth in inputs():
            if [parent["id"], truth["kind"]] == a.example and not truth.get("unavailable"):
                print(canonical(release(parent, truth)))
                return
        p.error("no such example")
    elif a.ngspice:
        require(not a.summary, "aggregate after measurement")
        for parent, truth in inputs():
            if a.boards and parent["id"] not in a.boards:
                continue
            key = parent["id"] + "-" + truth["kind"]
            item = score(parent, truth, a.ngspice)
            put_once(a.out / (key + ".json"), json_bytes(item))
            print(key, item["status"], (item.get("best") or {}).get("count"), flush=True)
    else:
        require(not a.boards, "select boards only for replay")
        aggregate(a.out, a.summary)


if __name__ == "__main__":
    main()
