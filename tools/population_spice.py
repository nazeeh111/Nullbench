"""Independent ngspice confirmation of every census failure and both shared tests."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import math
import os
import tempfile
from pathlib import Path

from nullbench.model import (
    Spec,
    Tone,
    canonical,
    decision,
    decode,
    digest,
    read,
    require,
    spice,
    voltage,
)
from nullbench.storage import put_once
from tools.census import run_program
from tools.hunt import save_checked
from tools.population import ROOT, fingerprint, inputs, keyset
from tools.spicecheck import parse_output, run_deck

CACHE = Path(".work/menu-ngspice")


def requests(data, rows):
    nets = keyset(data)
    prior = tuple(Tone(**x) for x in data["old"]["legacy"] + data["old"]["added"])
    seen = set(prior)
    for key, item in sorted(rows.items()):
        if item["status"] != "counterexample":
            continue
        w = item["witness"]
        extra = [Tone(w["hz"], w["recipe"]), Tone(**item["joint"]), Tone(**item["retain"])]
        require(set(prior).isdisjoint(extra), "extra already tested")
        seen.update(extra)
        yield key, nets[key], tuple(sorted(set(prior) | set(extra))), set(extra)
    # Chunk long reference sweeps so the same bounded single-deck timeout applies.
    cols = sorted(seen)
    for i in range(0, len(cols), 48):
        yield "reference-" + str(i // 48), data["reference"], tuple(cols[i : i + 48]), set()


def evaluate(job, s, out):
    key, net, tones, extras = job
    measured = parse_output(out)
    require(set(measured) == {q.hz for q in tones}, "missing observed points")
    worst = 0
    nominal = {}
    for t in tones:
        g = measured[t.hz]
        require(math.isfinite(g), "nonfinite reading")
        if t.hz not in nominal:
            nominal[t.hz] = abs(voltage(net, t.hz))
        worst = max(worst, abs(g - nominal[t.hz]))
        status = decision(s.band(t.hz), g, s.recipe(t.recipe).guard)
        require(status == ("fail" if t in extras else "pass"), f"wrong observed result {key} {t}")
    require(worst < 1e-7, "external voltage differs")
    return len(measured), worst


def family(root, data, engine, program, cache, check=False):
    s = Spec.parse(data["spec"])
    folder = root / s.name
    expected = read(folder / "prices.json")
    records = decode(gzip.decompress((folder / "records.json.gz").read_bytes()))
    require(digest(records) == expected["records_id"], "wrong records")
    target = folder / "ngspice.jsonl.gz"
    if target.exists():
        stored = iter(gzip.decompress(target.read_bytes()).splitlines(keepends=True))
    else:
        require(not check, "missing raw solver evidence")
        stored = None
    buffer = io.BytesIO()
    point_count = failures = decks = 0
    worst = 0
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as tmp:
        cwd = Path(tmp).resolve()
        (cwd / "spinit").touch()
        env = dict(SPICE_SCRIPTS=str(cwd), HOME=str(cwd), LC_ALL="C", PATH=os.defpath)
        for job in requests(data, records):
            key, net, tones, extras = job
            text = spice(net, tones)
            binding = digest([engine, key, text])
            path = cache / s.name / (key + ".json.gz")
            if stored is not None:
                line = next(stored, b"")
            elif path.exists():
                line = gzip.decompress(path.read_bytes())
            else:
                require(not check and program, "no solver")
                stdout = run_deck(str(program), cwd, env, text)
                line = (
                    canonical(dict(key=key, request_id=binding, deck=text, raw=stdout)) + "\n"
                ).encode()
            record = decode(line)
            require(
                record["key"] == key and record["request_id"] == binding and record["deck"] == text,
                "wrong solver request",
            )
            count, error = evaluate(job, s, record["raw"])
            if stored is None and not path.exists():
                put_once(path, gzip.compress(line, mtime=0))
            buffer.write(line)
            worst = max(worst, error)
            decks += 1
            point_count += count
            failures += int(bool(extras))
            if not check and decks % 100 == 0:
                print("ngspice", s.name, decks, flush=True)
    if stored is not None:
        require(next(stored, None) is None, "additional solver rows")
    else:
        put_once(target, gzip.compress(buffer.getvalue(), compresslevel=9, mtime=0))
    require(failures == expected["targets"], "missing solver checks")
    report = dict(
        family=s.name,
        engine=engine,
        confirmed=failures,
        points=point_count,
        decks=decks,
        price_id=digest(expected),
        raw_id=hashlib.sha256(buffer.getvalue()).hexdigest(),
        max_error=round(worst, 14),
    )
    save_checked(folder / "ngspice.json", report, check)
    print("Independent AC", s.name, failures, point_count, report["max_error"], flush=True)
    return report


def collect(root, check=False):
    reports = {}
    for data in inputs():
        name = data["spec"]["name"]
        row = read(root / name / "ngspice.json")
        require(
            row["price_id"] == digest(read(root / name / "prices.json"))
            and row["engine"] == read(root / "engine.json"),
            "mixed solver receipts",
        )
        reports[name] = row
    total = {k: sum(x[k] for x in reports.values()) for k in ["decks", "points", "confirmed"]}
    require(
        total["confirmed"] == read(root / "summary.json")["totals"]["targets"],
        "missing confirmations",
    )
    document = dict(
        format="nullbench-structural-ac/1",
        totals=total,
        families=reports,
        largest_error=max(r["max_error"] for r in reports.values()),
    )
    save_checked(root / "ngspice-summary.json", document, check)
    print(total, document["largest_error"], flush=True)
    return document


def run(root, exe=None, cache=CACHE, check=False, which=None):
    require(read(root / "lock.json") == fingerprint(), "different design set")
    if check:
        require(not exe, "saved verification never calls the simulator")
        program, engine = None, read(root / "engine.json")
    else:
        require(exe, "supply a trusted executable or --check")
        program, engine = run_program(exe)
        save_checked(root / "engine.json", engine, False)
    selected = [case for case in inputs() if not which or case["spec"]["name"] == which]
    require(selected, "unknown family")
    for case in selected:
        family(root, case, engine, program, cache, check)
    if not which:
        return collect(root, check)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--ngspice", type=Path)
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--check", action="store_true")
    p.add_argument("--family")
    opt = p.parse_args()
    run(opt.out, opt.ngspice, opt.cache, opt.check, opt.family)
