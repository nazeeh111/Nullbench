"""Rebuild explicit extreme and interior units and replay their probes via ngspice."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import math
import os
import tempfile
from collections import Counter
from fractions import Fraction as F
from itertools import product
from pathlib import Path

from nullbench.model import (
    Tone,
    canonical,
    decision,
    decode,
    digest,
    load_case,
    read,
    require,
    spice,
    voltage,
)
from nullbench.search import replay
from nullbench.storage import put_once
from tools.branch_box import Errors
from tools.census import run_program
from tools.covering import optimize, verify
from tools.hunt import save_checked
from tools.portfolio import ROOT
from tools.sequence import seeds
from tools.spicecheck import parse_output, run_deck
from tools.variation import as_ranges

CACHE = Path(".work/portfolio-spice")
DIAGONAL = {"tank": -91, "match": -28}


def number(k):
    return tuple(F(v) for v in k)


def specimen(ref, parts, point):
    return [*ref, *[[*item[:3], float(value)] for item, value in zip(parts, point, strict=True)]]


def passage(net, frequencies):
    # The offsets are actual frequencies, never new instrument commands. An
    # installed edge can have a 99 Hz or 100001 Hz realization.
    require(all(type(h) is int and 99 <= h <= 100001 for h in frequencies), "unbounded replay")
    header = spice(net, []).split("quit\n.endc", 1)[0]
    return (
        header
        + "".join(f"ac lin 1 {h} {h}\nprint frequency vm(out)\n" for h in sorted(frequencies))
        + "quit\n.endc\n.end\n"
    )


def corner_cover(data, spec, parts, proof):
    box = Errors().bounds(parts)
    seed = set(seeds(box))
    cases = {
        k: as_ranges(spec, row["intervals"])
        for k, row in proof["support"].items()
        if number(row["values"]) in seed
    }
    require(len(cases) == len(seed) == 9, "missing corner or nominal unit")
    solution = optimize(spec, cases, cases)
    verify(data["spec"], cases, cases, solution)
    return solution


def instances(name, parts, proof):
    box = Errors().bounds(parts)
    points = {number(row["values"]) for row in proof["support"].values()}
    for pt in product(*((a, (a + b) / 2, b) for a, b in box)):
        points.add(pt)
    if name in DIAGONAL:
        offset = DIAGONAL[name]
        example = tuple(
            F(str(q[3])) * F(10000 + t * offset, 10000)
            for q, t in zip(parts, (5, 10, 5), strict=True)
        )
        points.add(example)
    else:
        example = None
    for p in sorted(points):
        require(all(a <= v <= b for v, (a, b) in zip(p, box, strict=True)), "outside tolerance box")
        yield "path" if p == example else "u" + digest([str(x) for x in p])[:12], p


def diagnose(values, test, s, offset):
    t = Tone(**test)
    h = t.hz
    b = s.band(h)
    u = s.recipe(t.recipe).guard
    g = values[h]
    status = decision(b, g, u)
    lo = min(values[h + q] for q in offset) - 2 * u
    hi = max(values[h + q] for q in offset) + 2 * u
    return dict(
        **test,
        gain=round(g, 11),
        nominal=status,
        pass_at_offsets=max(0.0, lo) >= b.minimum and hi <= b.maximum,
        fail_at_offsets=lo > b.maximum or hi < b.minimum,
    )


def family(root, name, engine, program, check, tmp, env, cache=CACHE):
    folder = root / name
    data = read(folder / "case.json")
    s, ref, nets = load_case(data)
    proof = read(folder / "cover.json")
    before = read(folder / "before.json")
    summary = read(folder / "receipt.json")["result"]
    require(
        summary["proof_id"] == digest(proof)
        and proof["case_id"] == digest(data)
        and proof["errors"] == vars(Errors())
        and proof["prior_id"] == digest(before),
        "wrong proof or case",
    )
    parts = nets[proof["alternative"]][-3:]
    quick = corner_cover(data, s, parts, proof)
    panel = quick["tests"]
    prior = before["legacy"] + before["added"]
    final = proof["lower"]["tests"]
    require(
        [*prior, *final] == before["legacy"] + read(folder / "final.suite.json")["added"],
        "changed command list",
    )
    offset = (-1, 0, 1)
    frequency = {q["hz"] + df for q in prior + panel + final for df in offset}
    path = root / "validation" / (name + ".jsonl.gz")
    buffer = io.BytesIO()
    if path.exists():
        stored = iter(gzip.decompress(path.read_bytes()).splitlines(keepends=True))
    else:
        stored = None
    records = {"reference": ref}
    for key, point in instances(name, parts, proof):
        require(key not in records, "point collision")
        records[key] = specimen(ref, parts, point)
    stats = Counter()
    gap = 0.0
    detail = None
    for key, net in records.items():
        deck = passage(net, frequency)
        request = digest([engine, key, deck])
        frame = cache / name / (key + ".json.gz")
        if stored is not None:
            line = next(stored, b"")
        elif frame.exists():
            line = gzip.decompress(frame.read_bytes())
        else:
            require(program and not check, "missing raw validation")
            raw = run_deck(str(program), tmp, env, deck)
            line = (canonical(dict(request=request, key=key, deck=deck, raw=raw)) + "\n").encode()
        item = decode(line)
        require(
            item["request"] == request and item["key"] == key and item["deck"] == deck,
            "wrong validation job",
        )
        values = parse_output(item["raw"])
        require(set(values) == frequency, "missing validation point")
        for h, v in values.items():
            diff = abs(v - abs(voltage(net, h)))
            require(math.isfinite(diff) and diff < 1e-7, "wrong ngspice value")
            gap = max(gap, diff)

        def diagnostic(tests):
            return [diagnose(values, q, s, offset) for q in tests]

        earlier, cheap, all_tests = map(diagnostic, (prior, panel, final))
        stats["points"] += len(values)
        stats["decks"] += 1
        ok = all(q["pass_at_offsets"] for q in earlier)
        if proof["status"] == "guaranteed":
            require(ok, "promised installed pass failed")
        if key == "reference":
            require(all(q["pass_at_offsets"] for q in cheap + all_tests), "control sensitivity")
        else:
            stats["realizations"] += 1
            stats["prior_pass_at_offsets"] += int(ok)
            hit = any(q["fail_at_offsets"] for q in all_tests)
            require(hit, "combination lost an explicit realization")
            stats["covered"] += 1
            stats["corner_combo_cannot_force_failure"] += int(
                not any(q["fail_at_offsets"] for q in cheap)
            )
            stats["corner_combo_passes_nominal"] += int(all(q["nominal"] == "pass" for q in cheap))
            if key == "path":
                detail = dict(
                    offset_pct=DIAGONAL[name],
                    parts=net[-3:],
                    prior=earlier,
                    seed_only=cheap,
                    certified=all_tests,
                    request=request,
                )
                if name == "match":
                    require(
                        all(q["nominal"] == "pass" for q in earlier + cheap)
                        and any(q["nominal"] == "fail" for q in all_tests),
                        "lost off-corner example",
                    )
                    challenge = {**data, "builds": {"interior": net}}
                    baseline = {**before, "added": before["added"] + panel}
                    require(
                        replay(challenge, baseline, net)["verdict"] == "pass"
                        and replay(challenge, read(folder / "final.suite.json"), net)["verdict"]
                        == "fail",
                        "unexpected diagnostic grade",
                    )
                    for f, document in [
                        ("case.json", challenge),
                        ("four.suite.json", baseline),
                        ("six.suite.json", read(folder / "final.suite.json")),
                    ]:
                        save_checked(root / "interior" / f, document, check)
        buffer.write(line)
        if not check and stored is None and not frame.exists():
            put_once(frame, gzip.compress(line, mtime=0))
    if stored is None:
        require(not check, "no raw data")
        put_once(path, gzip.compress(buffer.getvalue(), compresslevel=9, mtime=0))
    else:
        require(next(stored, None) is None, "extra raw data")
    result = dict(
        source=digest(proof),
        engine=engine,
        raw_id=hashlib.sha256(buffer.getvalue()).hexdigest(),
        seed=quick,
        detail=detail,
        statistics=dict(stats),
        worst_error=round(gap, 14),
    )
    save_checked(root / "validation" / (name + ".json"), result, check)
    print(
        name, len(records), stats["points"], stats["corner_combo_cannot_force_failure"], flush=True
    )
    return result


def run(root=ROOT, exe=None, check=False):
    stamp = root / "validation/engine.json"
    if check:
        require(not exe, "verification replays stored results")
        program, engine = None, read(stamp)
    else:
        require(exe, "supply a trusted ngspice binary")
        program, engine = run_program(exe)
        save_checked(stamp, engine, False)
    study = read(root / "summary.json")
    rows = {}
    counts = Counter()
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as temp:
        tmp = Path(temp).resolve()
        (tmp / "spinit").touch()
        env = dict(SPICE_SCRIPTS=str(tmp), HOME=str(tmp), LC_ALL="C", PATH=os.defpath)
        for name in sorted(study["families"]):
            row = family(root, name, engine, program, check, tmp, env)
            require(study["families"][name]["proof_id"] == row["source"], "wrong proof")
            counts.update(row["statistics"])
            rows[name] = row
    require(len(rows) == 10, "missing probes")
    report = dict(
        format="nullbench-sequence-ac/1",
        study=digest(study),
        totals=dict(counts),
        families={name: digest(row) for name, row in rows.items()},
        largest_error=max(row["worst_error"] for row in rows.values()),
    )
    save_checked(root / "validation/summary.json", report, check)
    print(dict(counts), report["largest_error"], flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--ngspice", type=Path)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.out, a.ngspice, a.check)
