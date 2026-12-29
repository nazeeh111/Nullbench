"""Run the independent C++ star-mesh solver on all 20,944 structural variants."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from nullbench.model import Spec, canonical, decode, digest, read, require
from nullbench.storage import decision_table, put_once
from tools.audit import at, sweep
from tools.hypotheses import branches, parts
from tools.redesign_lock import ROOT as FOLLOW
from tools.redesign_lock import verify_study

ROOT = Path("output/enumeration")
CACHE = Path(".work/enumeration")
PROTOCOL = Path("docs/ENUMERATION.md")


def inputs():
    for f in sorted(Path("bench/specs").glob("*/*.json")):
        d = read(f)
        old = read(Path("results/suites") / f.name)
        addition = FOLLOW / f.stem / "suite.json"
        saved = read(addition) if addition.exists() else old
        require(
            saved["added"][: len(old["added"])] == old["added"]
            and saved["legacy"] == old["legacy"],
            "prior missing",
        )
        yield dict(reference=d["reference"], spec=d["spec"], old=old, follow=saved)


def keyset(data):
    ref = data["reference"]
    bank = {}
    for dest, r, l, c in branches():
        net = [*ref, *parts(ref, r, l, c, dest)]
        ident = "d" + digest(net)[:12]
        require(ident not in bank, "duplicate structural case")
        bank[ident] = net
    require(len(bank) == 1904, "incomplete branch inventory")
    return bank


def fingerprint():
    return dict(
        structural_id=digest(verify_study()),
        inputs=digest(list(inputs())),
        protocol=hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
        sweep=hashlib.sha256(Path("tools/sweep.cpp").read_bytes()).hexdigest(),
    )


def classify(initial, ranges):
    states = {at(ranges, t) for t in initial}
    if "fail" in states:
        return "initial_failure"
    if "uncertain" in states:
        return "initial_uncertain"
    all_results = {v for sub in ranges.values() for _, _, v in sub}
    if "fail" in all_results:
        return "counterexample"
    if "uncertain" in all_results:
        return "unresolved"
    return "conforming_on_grid"


def check_ranges(spec, ranges):
    require(set(ranges) == {r.name for r in spec.recipes}, "wrong profile")
    for steps in ranges.values():
        j = 0
        for b in spec.bands:
            pos = b.lo
            while pos <= b.hi:
                low, high, result = steps[j]
                require(
                    low == pos and pos <= high <= b.hi and result in {"pass", "fail", "uncertain"},
                    "truncated or overlapping segments",
                )
                pos = high + 1
                j += 1
        require(j == len(steps), "extra grid labels")


def grid_path(root, name):
    return root / "grids" / (name + ".json.gz")


def load_grid(root, data):
    s = Spec.parse(data["spec"])
    source = decision_table(grid_path(root, s.name))
    require(source["request"] == digest(data) and source["family"] == s.name, "different family")
    require(set(source["rows"]) == set(keyset(data)), "incomplete grid")
    check_ranges(s, source["reference"])
    require(
        all(v == "pass" for steps in source["reference"].values() for _, _, v in steps),
        "reference failed",
    )
    old = [*data["old"]["legacy"], *data["old"]["added"]]
    states = Counter()
    for spans in source["rows"].values():
        check_ranges(s, spans)
        states[classify(old, spans)] += 1
    require(dict(states) == source["counts"], "different grid verdict")
    return source


def run_family(binary, data, root, cache):
    spec = Spec.parse(data["spec"])
    name = spec.name
    path = grid_path(root, name)
    if path.exists() or path.with_suffix("").is_file():
        src = load_grid(root, data)
        print("Rechecked", name, src["counts"], flush=True)
        return src
    bank = keyset(data)
    keys = list(bank)
    reference = None
    rows = {}
    for index in range(0, len(keys), 64):
        sub = keys[index : index + 64]
        payload = dict(
            spec=data["spec"], reference=data["reference"], builds={k: bank[k] for k in sub}
        )
        p = cache / (name + f"-{index:04}.json.gz")
        if p.exists():
            prior = decode(gzip.decompress(p.read_bytes()))
            require(
                prior["request"] == digest(payload) and prior["id"] == digest(prior["items"]),
                "changed grid batch",
            )
            records = prior["items"]
        else:
            records = dict(sweep(str(binary), payload))
            req = dict(request=digest(payload), items=records, id=digest(records))
            put_once(p, gzip.compress(canonical(req).encode(), mtime=0))
        ref = records.pop("reference")
        require(
            set(records) == set(sub) and (reference is None or reference == ref),
            "inconsistent solver batches",
        )
        reference = ref
        rows.update(records)
        if len(rows) % 512 == 0:
            print(name, len(rows), flush=True)
    old = [*data["old"]["legacy"], *data["old"]["added"]]
    counts = Counter(classify(old, r) for r in rows.values())
    candidate = dict(
        request=digest(data), family=name, rows=rows, counts=dict(counts), reference=reference
    )
    put_once(path, gzip.compress(canonical(candidate).encode(), compresslevel=9, mtime=0))
    require(candidate == load_grid(root, data), "truncated enumeration")
    print("Completed", name, len(bank) * spec.size, dict(counts), flush=True)
    return candidate


def record_all(root, grids, cases, proof, check):
    body = {}
    totals = Counter()
    for data, rows in zip(cases, grids, strict=True):
        s = Spec.parse(data["spec"])
        totals.update(rows["counts"])
        body[s.name] = dict(
            grid_id=digest(rows), choices=s.size, builds=len(rows["rows"]), counts=rows["counts"]
        )
    result = dict(
        format="nullbench-structural-census/1",
        lock=proof,
        totals=dict(totals),
        profiles=sum(item["choices"] * item["builds"] for item in body.values()),
        families=body,
    )
    require(sum(totals.values()) == 20944 and len(body) == 11, "incomplete cases")
    if not check:
        put_once(root / "grid-summary.json", (canonical(result) + "\n").encode())
    require(read(root / "grid-summary.json") == result, "grid summary changed")
    print("All variants", result["profiles"], result["totals"], flush=True)
    return result


def run(root=ROOT, cache=CACHE, workers=2, check=False):
    proof = fingerprint()
    cases = list(inputs())
    if check:
        grids = [load_grid(root, d) for d in cases]
    else:
        require(1 <= workers <= 4, "one to four workers")
        cfg = (canonical(proof) + "\n").encode()
        put_once(root / "lock.json", cfg)
        put_once(cache / "lock.json", cfg)
        with tempfile.TemporaryDirectory(dir=cache, ignore_cleanup_errors=True) as d:
            binary = (Path(d) / "grid").resolve()
            subprocess.run(
                ["c++", "-std=c++17", "-O3", "tools/sweep.cpp", "-o", str(binary)],
                check=True,
                timeout=120,
            )
            with ThreadPoolExecutor(max_workers=workers) as pool:
                grids = list(pool.map(lambda arg: run_family(binary, arg, root, cache), cases))
    require(proof == read(root / "lock.json"), "changed experiment")
    return record_all(root, grids, cases, proof, check)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.out, a.cache, a.workers, a.check)
