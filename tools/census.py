"""Independent AC replay of every bandwidth alternative, including rejected designs.

Uses a local ngspice executable only when --ngspice is supplied. The usual
--check path reads the saved, losslessly compressed ASCII sweep files.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import math
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from fractions import Fraction
from pathlib import Path

from nullbench.model import canonical, decode, digest, read, require
from nullbench.storage import put_once
from tools.bandwidth import SUMMARY
from tools.crossing import (
    DF,
    ROOT,
    RULES,
    axis,
    circuit,
    menu,
    population,
    screen,
    transfer,
    verify_locked,
)
from tools.crossing_spice import source, waves
from tools.weaver_check import grade as upstream_grade
from tools.weaver_check import reviewed_functions

CACHE = Path(".work/crossing-raw")
DATA = "raw.jsonl.gz"
RECORD = "replay.json"
MODES = ("nominal", "bounded")


def sha(x):
    return hashlib.sha256(x).hexdigest()


def specifications(row):
    for name, rule in RULES.items():
        yield name, f"dec {rule['points']} {rule['lo']} {rule['hi']}", axis(rule)
    yield "integer", "lin 401 1000 1400", list(range(1000, 1401))
    if row:
        for name, x in row["continuous"].items():
            if x["early"]:
                h = float(Fraction(x["below_hz"]))
                require(1000 < h < 1400, "early witness moved")
                yield name + "_point", f"lin 1 {h:.17g} {h:.17g}", [h]


def deck(p, requests):
    before = source(circuit(p), "dec 1 1 10", "unused").partition("ac dec")[0]
    lines = [before.rstrip()]
    for name, card, _ in requests:
        lines.extend(["ac " + card, "write " + name + ".raw v(VIN) v(VOUT)"])
    return "\n".join([*lines, "quit", ".endc", ".end", ""])


def run_program(path):
    exe = Path(shutil.which(str(path)) or path).resolve(strict=True)
    run = subprocess.run([str(exe), "-v"], capture_output=True, text=True, check=True, timeout=10)
    version = re.search(r"ngspice-[0-9.]+", run.stdout + run.stderr)
    require(version, "not an ngspice binary")
    return exe, dict(program=version[0], sha256=sha(exe.read_bytes()))


def generate(tmp, exe, text, requests):
    (tmp / "circuit.cir").write_text(text, encoding="ascii")
    for name, _, _ in requests:
        output = tmp / (name + ".raw")
        require(not output.exists(), "stale raw output")
    run = subprocess.run(
        [str(exe), "-n", "-b", "circuit.cir"],
        cwd=tmp,
        env={
            "HOME": str(tmp),
            "SPICE_SCRIPTS": str(tmp),
            "LANG": "C",
            "LC_ALL": "C",
            "PATH": os.defpath,
        },
        capture_output=True,
        text=True,
        timeout=25,
    )
    require(
        run.returncode == 0
        and not run.stderr.strip()
        and not re.search(r"error:|warning:", run.stdout, re.I),
        f"unexpected solver response {run.stderr[:240]} {run.stdout[-180:]}",
    )
    outputs = {}
    for name, _, _ in requests:
        path = tmp / (name + ".raw")
        outputs[name] = path.read_bytes().decode("ascii")
        path.unlink()
    return outputs


def upstream(helpers, folder, raw, chosen):
    path = folder / "upstream.raw"
    path.write_bytes(raw["weaver"].encode("ascii"))
    original, _ = helpers["_parse_raw_ascii"](path)
    records = {"original": upstream_grade(helpers, original)}
    if not chosen:
        return records
    path.write_bytes(raw["integer"].encode("ascii"))
    points, _ = helpers["_parse_raw_ascii"](path)
    for k, h in chosen.items():
        first = next(i for i, v in enumerate(original["frequency"]) if v.real > h)
        j = h - 1000
        require(abs(points["frequency"][j] - h) < 1e-9, "wrong upstream setting")
        amended = {
            name: xs[:first] + [points[name][j]] + xs[first:] for name, xs in original.items()
        }
        records[k] = upstream_grade(helpers, amended)
    return records


def grade(key, p, req, raw, initial, row, study, tmp, fn, spec):
    require(set(raw) == {x[0] for x in req}, "missing or extra grid")
    points = {}
    worst = 0
    for name, _, expected in req:
        pairs = waves(raw[name])
        require(
            len(pairs) == len(expected)
            and all(math.isclose(h, c, rel_tol=1e-10) for (h, _), c in zip(pairs, expected)),
            "wrong sampling grid",
        )
        worst = max(worst, max(abs(v - transfer(p, h)) for h, v in pairs))
        points[name] = pairs
    require(worst < 1e-7, f"{key} disagrees with AC formula")
    orig = {mode: screen(mode, points[mode]) for mode in RULES}
    for mode, v in orig.items():
        reference = initial["sampled"][mode]
        require(
            v["passed"] == reference["passed"]
            and abs(v["crossing_hz"] - reference["crossing_hz"]) < 1e-4,
            "published decision changed",
        )
    eligible = all(v["passed"] for v in orig.values())
    require((row is not None) == eligible, "joint eligibility changed")
    threshold = {"weaver": abs(points["weaver"][0][1]) / math.sqrt(2), "circuitci": DF}
    below = {}
    single = {}
    group = {}
    chosen = {}
    if eligible:
        for mode, record in row["continuous"].items():
            if record["early"]:
                h, z = points[mode + "_point"][0]
                deficit = threshold[mode] - abs(z)
                require(deficit > 0, "no early violation")
                below[mode] = dict(hz=h, deficit=round(deficit, 12))
        for mode in MODES:
            if not initial[mode]:
                continue
            applied = initial[mode]
            f = applied["hz"]
            chosen[mode] = f
            value = points["integer"][f - 1000]
            delta = min(threshold.values()) - abs(value[1])
            require(
                delta > applied["guard"] * (1 + (mode == "bounded")),
                "single test no longer decisive",
            )
            after = {k: screen(k, sorted(points[k] + [value], key=lambda q: q[0])) for k in RULES}
            require(
                all(not c["passed"] for c in after.values()), "accepted after added observation"
            )
            single[mode] = dict(hz=f, after=after)
            hits = []
            for t in study[mode]["tests"]:
                idx = t["hz"] - 1000
                u = spec.recipe(t["recipe"]).guard
                radius = int(mode == "bounded")
                if all(
                    min(threshold.values()) - abs(points["integer"][i][1]) > u * (radius + 1)
                    for i in range(idx - radius, idx + radius + 1)
                ):
                    hits.append(t["hz"])
            covered = sorted(
                t["hz"] for g in study[mode]["groups"] for t in g["tests"] if key in t["hits"]
            )
            require(hits and set(covered) <= set(hits), "group settings do not reproduce")
            group[mode] = hits
    original = None
    if fn:
        original = upstream(fn, tmp, raw, chosen)
        for mode, v in original.items():
            benchmark = orig["weaver"] if mode == "original" else single[mode]["after"]["weaver"]
            require(
                v["hz"] == benchmark["crossing_hz"]
                and (all(x == "passed" for x in v["checks"].values()) == benchmark["passed"]),
                "upstream comparison",
            )
    return dict(
        sampled=orig,
        witnesses=below,
        individual=single,
        shared_hz=group,
        peak_delta=round(worst, 14),
    ), original


def file_bytes(path):
    with gzip.open(path, "rb") as f:
        yield from f


def audit(root, exe=None, source_path=None, cache=CACHE, check=False, limit=None):
    require(not limit or not check, "partial check")
    lock = verify_locked()
    s = menu()
    d = read(root / "study.json")
    study = read(root / SUMMARY)
    require(d["protocol"] == lock["protocol"] and digest(d) == study["study_id"], "stale inputs")
    fn = reviewed_functions(source_path) if source_path else None
    dest = root / "census"
    expected = read(dest / RECORD) if check else None
    if exe:
        require(not check, "use a separate output folder for new solver data")
        program, engine = run_program(exe)
        cache.mkdir(parents=True, exist_ok=True)
        put_once(cache / "engine.json", (canonical(engine) + "\n").encode())
    else:
        require(check, "supply ngspice or use --check")
        engine = expected["engine"]
        stored = file_bytes(dest / DATA)
    buffer = io.BytesIO()
    summary = {}
    reviewed = {}
    npoints = 0
    checksum = hashlib.sha256()
    Path(".work").mkdir(exist_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as scratch,
        gzip.GzipFile(fileobj=buffer, mode="wb", compresslevel=6, mtime=0) as archive,
    ):
        cwd = Path(scratch).resolve()
        (cwd / "spinit").touch()
        for i, (key, p) in enumerate(sorted(population())):
            if limit and i >= limit:
                break
            detail = study["cases"].get(key)
            req = list(specifications(detail))
            text = deck(p, req)
            request = digest(dict(key=key, deck_sha=sha(text.encode("ascii")), engine=engine))
            if exe:
                path = cache / (key + ".json.gz")
                if path.exists():
                    line = gzip.decompress(path.read_bytes())
                else:
                    raw = generate(cwd, program, text, req)
                    line = (canonical(dict(key=key, request=request, raw=raw)) + "\n").encode()
            else:
                line = next(stored)
            item = decode(line)
            require(
                item["key"] == key and item["request"] == request, "request or simulator changed"
            )
            row, verified = grade(
                key, p, req, item["raw"], d["records"][key], detail, study, cwd, fn, s
            )
            summary[key] = row
            if fn:
                reviewed[key] = verified
            npoints += sum(len(hz) for _, _, hz in req)
            checksum.update(line)
            if exe:
                if not path.exists():
                    put_once(path, gzip.compress(line, compresslevel=5, mtime=0))
                archive.write(line)
            if i % 100 == 0:
                print("Replayed", i + 1, key, flush=True)
        if not exe:
            require(next(stored, None) is None, "additional records")
    counts = Counter()
    for row in summary.values():
        counts["joint_pass"] += int(all(x["passed"] for x in row["sampled"].values()))
        counts["earlier_both"] += int(len(row["witnesses"]) == 2)
        for mode in MODES:
            counts[mode] += int(mode in row["individual"])
            counts["shared_" + mode] += int(bool(row["shared_hz"].get(mode)))
    print("AC", len(summary), npoints, dict(counts), flush=True)
    if limit:
        return
    require(
        len(summary) == d["population"]
        and counts["joint_pass"] == len(study["cases"])
        and counts["earlier_both"] == study["counts"]["both_early"]
        and all(counts[m] == counts["shared_" + m] == study[m]["alternatives"] for m in MODES),
        "wrong census",
    )
    result = dict(
        format="nullbench-bandwidth-census/1",
        engine=engine,
        study_id=digest(d),
        coverage_id=digest(study),
        rows=summary,
        points=npoints,
        counts=dict(counts),
        raw_sha256=checksum.hexdigest(),
        worst_delta=max(x["peak_delta"] for x in summary.values()),
    )
    if fn:
        receipt = dict(
            format="nullbench-weaver-census/1",
            revision=lock["circuit-weaver"]["revision"],
            raw_sha256=result["raw_sha256"],
            records=reviewed,
        )
        if not check:
            put_once(dest / "weaver.json", (canonical(receipt) + "\n").encode())
        require(receipt == read(dest / "weaver.json"), "upstream replay changed")
    if (dest / "weaver.json").exists():
        receipt = read(dest / "weaver.json")
        require(
            receipt["revision"] == lock["circuit-weaver"]["revision"]
            and receipt["raw_sha256"] == result["raw_sha256"]
            and set(receipt["records"]) == set(summary),
            "wrong upstream evidence",
        )
        for key, row in summary.items():
            comparator = receipt["records"][key]
            require(
                set(comparator) == {"original", *row["individual"]},
                "incomplete upstream comparison",
            )
            for mode, outcome in comparator.items():
                v = (
                    row["sampled"]["weaver"]
                    if mode == "original"
                    else row["individual"][mode]["after"]["weaver"]
                )
                require(
                    outcome["hz"] == v["crossing_hz"]
                    and set(outcome["checks"]) == {"bandwidth_hz_min", "bandwidth_hz_max"}
                    and all(
                        state == ("passed" if valid else "failed")
                        for state, valid in [
                            (outcome["checks"]["bandwidth_hz_min"], v["crossing_hz"] >= 1580),
                            (outcome["checks"]["bandwidth_hz_max"], v["crossing_hz"] <= 1605),
                        ]
                    ),
                    "saved upstream decision differs",
                )
    if not check:
        put_once(dest / DATA, buffer.getvalue())
        put_once(dest / RECORD, (canonical(result) + "\n").encode())
    require(read(dest / RECORD) == result, "census did not reproduce")
    return result


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--ngspice", type=Path)
    a.add_argument("--weaver", type=Path)
    a.add_argument("--root", type=Path, default=ROOT)
    a.add_argument("--check", action="store_true")
    a.add_argument("--cache", type=Path, default=CACHE)
    a.add_argument("--limit", type=int, help="trial runs never publish")
    args = a.parse_args()
    audit(args.root, args.ngspice, args.weaver, args.cache, args.check, args.limit)
