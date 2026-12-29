"""A witness that no sequence of individually decisive readings is guaranteed."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import subprocess
import tempfile
from collections import Counter
from dataclasses import asdict
from fractions import Fraction as F
from itertools import product
from math import gcd
from pathlib import Path

from nullbench.forest import Response, sign
from nullbench.model import Spec, Tone, canonical, decode, digest, read, require
from nullbench.search import replay
from nullbench.storage import put_once
from tools.audit import at, sweep
from tools.branch_box import Errors
from tools.hunt import save_checked
from tools.population import inputs, keyset
from tools.portproof import identical, network_port, products
from tools.variation import ROOT as SOURCE
from tools.variation import single

ROOT = Path("output/limit")
CACHE = Path(".work/limits")


def snapshot():
    return dict(
        format="nullbench-limit-search/1",
        targets=digest(read(SOURCE / "summary.json")),
        study=hashlib.sha256(Path("docs/LIMIT-STUDY.md").read_bytes()).hexdigest(),
        profiles=digest(list(inputs())),
        compiler=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )


def realize(net, choice):
    parts = net[-3:]
    values = Errors().bounds(parts)
    out = list(net[:-3])
    for p, (lo, hi), t in zip(parts, values, choice, strict=True):
        value = lo if t < 0 else hi if t > 0 else (lo + hi) / 2
        actual = float(value)
        require(F(str(actual)) == value, "non-decimal realization")
        out.append([*p[:3], actual])
    return out


def response(port, parts):
    N, D, Z = port
    r, l, c = [F(str(p[-1])) for p in parts]
    from math import lcm

    u = lcm((c * l).denominator, (r * c).denominator, c.denominator)
    a, b, e = (int(u * x) for x in (r * c, l * c, c))

    def form(v, link):
        out = [0] * (len(v) + 2)
        for i, x in enumerate(v):
            out[i] += x * u
            out[i + 1] += a * x + link * e * Z[i]
            out[i + 2] += x * b
        return tuple(out)

    p = form(N, int(parts[2][2] == "in"))
    q = form(D, 1)
    v = gcd(*p, *q)
    p, q = tuple(x // v for x in p), tuple(x // v for x in q)
    aa, bb = products(p), products(q)
    v = gcd(*aa, *bb)
    return Response(0, p, q, tuple(x // v for x in aa), tuple(x // v for x in bb))


def eligible(s, p, prior):
    for raw in prior["legacy"] + prior["added"]:
        t = Tone(**raw)
        b = s.band(t.hz)
        g = F(str(s.recipe(t.recipe).guard))
        a = t.hz**2
        if sign(p.q, a, a) != 1:
            return False
        if b.minimum and sign(p.above(F(str(b.minimum)) + g), a, a) < 0:
            return False
        if g > F(str(b.maximum)) or sign(p.above(F(str(b.maximum)) - g), a, a) > 0:
            return False
    return True


def all_clear(s, p, guard):
    for b in s.bands:
        if any(v == "fail" for _, _, v in p.partition(b, guard)[0]):
            return False
    return True


def one(d, s, key, net, port):
    found = None
    for offsets in [(0, 0, 0), *product((-1, 1), repeat=3)]:
        unit = realize(net, offsets)
        r = response(port, unit[-3:])
        if not eligible(s, r, d["old"]):
            continue
        if not all_clear(s, r, 2 * min(F(str(q.guard)) for q in s.recipes)):
            continue
        clean = all_clear(s, r, 0)
        if found is None or clean:
            found = dict(
                choice=list(offsets),
                branch=unit[-3:],
                status="within_mask" if clean else "hideable",
                unit_id=digest(unit),
            )
            if clean:
                break
    if found:
        unit = realize(net, found["choice"])
        require(
            replay(single(d, key, unit), d["old"], unit)["verdict"] == "pass",
            "incorrect installed verdict",
        )
        return found
    return dict(status="unresolved")


def audit(binary, d, s, rows, nets, folder, check):
    # Supply two extra guards only to the external sweep engine. No such
    # profiles are used to acquire measurements.
    spec = asdict(s)
    smallest = min(r.guard for r in s.recipes)
    spec["recipes"] = [
        *spec["recipes"],
        dict(name="double", guard=2 * smallest),
        dict(name="exact", guard=0),
    ]
    prior = d["old"]["legacy"] + d["old"]["added"]
    selected = {}
    for k, v in rows.items():
        if v["status"] == "unresolved":
            continue
        unit = realize(nets[k], v["choice"])
        require(unit[-3:] == v["branch"] and digest(unit) == v["unit_id"], "realization changed")
        selected[k] = unit
    path = folder / "numeric.json.gz"
    if binary:
        checks = {}
        for i in range(0, len(selected), 40):
            unitblock = {k: selected[k] for k in sorted(selected)[i : i + 40]}
            spec_in = dict(reference=d["reference"], spec=spec, builds=unitblock)
            meshes = sweep(str(binary), spec_in)
            checks.update({k: dict(meshes[k]) for k in unitblock})
        if not check and not path.exists():
            put_once(path, gzip.compress(canonical(checks).encode(), mtime=0))
        require(decode(gzip.decompress(path.read_bytes())) == checks, "numeric disagreement")
    else:
        checks = decode(gzip.decompress(path.read_bytes()))
    require(set(selected) == set(checks), "wrong realization count")
    from types import SimpleNamespace

    from tools.population import check_ranges

    info = SimpleNamespace(
        recipes=[SimpleNamespace(name=q["name"]) for q in spec["recipes"]], bands=s.bands
    )
    for key, m in checks.items():
        check_ranges(info, m)
        require(all(at(m, t) == "pass" for t in prior), "different installed eligibility")
        require(all(v != "fail" for _, _, v in m["double"]), "possible mandatory rejection")
        require(
            (not any(v == "fail" for _, _, v in m["exact"]))
            == (rows[key]["status"] == "within_mask"),
            "different nominal disappearance",
        )
    return dict(networks=len(checks), grid_id=digest(checks), profiles=len(checks) * s.size * 2)


def family(root, cache, d, lock, binary, check, full):
    s = Spec.parse(d["spec"])
    folder = root / s.name
    port = network_port(d["reference"])
    nets = keyset(d)
    candidates = decode(gzip.decompress((SOURCE / s.name / "certificates.json.gz").read_bytes()))
    require(
        digest(candidates) == read(SOURCE / s.name / "summary.json")["certificates"],
        "changed source",
    )
    group = sorted(k for k, row in candidates.items() if row["status"] == "no_command")
    header = digest([lock, d, group])
    table = {}
    if check and not full:
        table = read(folder / "cases.json")
        require(set(table) == set(group), "wrong study cases")
    else:
        for i in range(0, len(group), 20):
            section = group[i : i + 20]
            memo = cache / s.name / f"{i:04}.json"
            if not full and memo.exists():
                item = read(memo)
                result = item["data"]
                require(
                    item["stamp"] == header
                    and digest(result) == item["digest"]
                    and set(result) == set(section),
                    "changed cache",
                )
            else:
                result = {k: one(d, s, k, nets[k], port) for k in section}
                if not check:
                    save_checked(
                        memo, dict(stamp=header, digest=digest(result), data=result), False
                    )
            table.update(result)
        save_checked(folder / "cases.json", table, check)
    if group:
        for choice in ((0, 0, 0), (-1, 1, 1)):
            unit = realize(nets[group[0]], choice)
            require(
                identical(response(port, unit[-3:]), Response.from_net(unit)), "different transfer"
            )
    external = audit(binary, d, s, table, nets, folder, check)
    result = dict(
        input_id=header,
        cases=digest(table),
        summary=dict(Counter(x["status"] for x in table.values())),
        numeric=external,
    )
    save_checked(folder / "summary.json", result, check)
    print(s.name, result["summary"], flush=True)
    return result


def run(root=ROOT, cache=CACHE, check=False, full=False):
    ctx = snapshot()
    save_checked(root / "lock.json", ctx, check)
    counts = Counter()
    records = {}
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as scratch:
        program = None
        if not check or full:
            program = Path(scratch).resolve() / "mesh"
            subprocess.run(
                ["c++", "-std=c++17", "-O3", "tools/sweep.cpp", "-o", str(program)],
                check=True,
                timeout=180,
            )
        for d in inputs():
            r = family(root, cache, d, ctx, program, check, full)
            counts.update(r["summary"])
            records[d["spec"]["name"]] = r
    require(
        sum(counts.values()) == read(SOURCE / "summary.json")["totals"]["no_command"],
        "incomplete obstruction study",
    )
    result = dict(
        format="nullbench-obstructions/1",
        lock=digest(ctx),
        families=records,
        totals=dict(counts),
        grid_labels=sum(r["numeric"]["profiles"] for r in records.values()),
    )
    save_checked(root / "summary.json", result, check)
    print(dict(counts), result["grid_labels"], flush=True)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--check", action="store_true")
    p.add_argument("--full", action="store_true")
    a = p.parse_args()
    run(a.out, a.cache, a.check, a.full)
