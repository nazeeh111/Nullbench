"""Compile an individual replay deck for each early crossing and gate spot plans."""

from __future__ import annotations

import argparse
import hashlib
import math
import tempfile
from collections import Counter
from fractions import Fraction
from pathlib import Path

from nullbench.emulator import demonstration_profile
from nullbench.model import (
    Band,
    Tone,
    canonical,
    decision,
    digest,
    load_case,
    observe,
    read,
    require,
)
from nullbench.plan import compile_plan
from nullbench.rp import validate
from nullbench.storage import put_once
from tools.bandwidth import SUMMARY, regrade, spot_case
from tools.census import generate, run_program
from tools.crossing import ROOT, RULES, circuit, population, transfer
from tools.crossing_spice import source, waves

FILE = "spot-index.json"
MODES = ("nominal", "bounded")


def create(root=ROOT):
    d = read(root / "study.json")
    c = read(root / SUMMARY)
    require(c["study_id"] == digest(d), "wrong crossing table")
    library = dict(population())
    case = spot_case(d)
    s, ref, _ = load_case(case)
    records = {}
    files = {}
    counts = Counter()
    for key, item in sorted(c["cases"].items()):
        if not all(z["early"] for z in item["continuous"].values()):
            continue
        row = d["records"][key]
        require(row["parameters"] == library[key], "outside declared population")
        net = circuit(library[key])
        model = {**case, "builds": {key: net}}
        load_case(model)
        prior = observe(s, net, s.legacy[0])
        entry = dict(
            primary_grid_pass=True, supplemental_1khz=prior, plans={}, deck=f"bandwidth/{key}.cir"
        )
        section = source(net, "dec 1 1 10", "unused").partition("ac dec")[0]
        lines = [section.rstrip()]

        def add(raw, card):
            lines.extend(["ac " + card, f"write {key}-{raw}.raw v(VIN) v(VOUT)"])

        for name, rule in RULES.items():
            add(name, f"dec {rule['points']} {rule['lo']} {rule['hi']}")
            hz = float(Fraction(item["continuous"][name]["below_hz"]))
            require(1000 < hz < 1400, "invalid fractional setting")
            add(name + "_point", f"lin 1 {hz:.17g} {hz:.17g}")
        for mode in MODES:
            chosen = row[mode]
            if not chosen:
                continue
            t = Tone(chosen["hz"], chosen["recipe"])
            s.cost(t)
            require(
                1000 < t.hz < 1400
                and observe(s, net, t)["verdict"] == "fail"
                and observe(s, ref, t)["verdict"] == "pass",
                "supplement mismatch",
            )
            add(mode, f"lin 1 {t.hz} {t.hz}")
            counts["simulation_" + mode] += 1
            if prior["verdict"] != "pass":
                counts["withheld_" + mode] += 1
                continue
            p = compile_plan(model, witness=t)
            validate(p, demonstration_profile(p), False)
            path = f"bandwidth/{key}-{mode}.plan.json"
            files[path] = (canonical(p) + "\n").encode()
            entry["plans"][mode] = dict(file=path, id=p["id"], test=t.to_dict())
            counts["spot_" + mode] += 1
        lines.extend(["quit", ".endc", ".end", ""])
        data = "\n".join(lines).encode()
        files[entry["deck"]] = data
        entry["deck_sha256"] = hashlib.sha256(data).hexdigest()
        records[key] = entry
    require(len(records) == c["counts"]["both_early"], "missing cases")
    return dict(
        format="nullbench-lowpass-bank/1",
        input_id=digest(d),
        source="simulated AC and disarmed supplemental gain only",
        counts=dict(counts),
        records=records,
    ), files


def replay_index(current, recorded, bank_id):
    """Keep the archived bytes and allow one ULP only on a re-solved display gain.

    A different program, deck, guard, grade, price or archived index is
    always an error. Recheck the display value with the circuit's closed form.
    """
    require(digest(recorded) == bank_id, "different recorded supplemental bank")
    if digest(current) == bank_id:
        return recorded
    nets = dict(population())
    require(current["records"].keys() == recorded["records"].keys(), "different supplemental cases")
    reconciled = {}
    for key, new in current["records"].items():
        old = recorded["records"][key]["supplemental_1khz"]
        display = new["supplemental_1khz"]
        a, b = display["gain"], old["gain"]
        if a != b:
            require(
                type(a) is float
                and type(b) is float
                and math.isfinite(a)
                and math.isfinite(b)
                and math.nextafter(b, a) == a,
                "changed supplemental gain",
            )
            analytic = abs(transfer(nets[key], 1000))
            limit = Band("onekhz", 1000, 1000, old["minimum"], old["maximum"])
            require(
                max(abs(analytic - x) for x in (a, b)) <= 8 * math.ulp(analytic)
                and all(
                    decision(limit, x, old["guard"]) == old["verdict"] for x in (a, b, analytic)
                ),
                "different supplemental decision",
            )
        reconciled[key] = {**new, "supplemental_1khz": {**display, "gain": b}}
    require(digest({**current, "records": reconciled}) == bank_id, "changed supplemental plans")
    return recorded


def store(root=ROOT, check=False):
    index, files = create(root)
    if not check:
        put_once(root / FILE, (canonical(index) + "\n").encode())
    recorded = read(root / FILE)
    if check and digest(index) != digest(recorded):
        index = replay_index(index, recorded, read(root / "spot-audit.json")["bank_id"])
    require(digest(index) == digest(recorded), "changed supplemental plans")
    return index, files


def execute(root, exe):
    # Use a single verified temporary directory. Every output is a local raw
    # text file, each generated exclusively by the freshly assembled deck.
    program, engine = run_program(exe)
    index, files = store(root, True)
    d = read(root / "study.json")
    proof = read(root / SUMMARY)
    results = {}
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as scratch:
        folder = Path(scratch).resolve()
        (folder / "spinit").touch()
        for i, (key, item) in enumerate(sorted(index["records"].items())):
            row = d["records"][key]
            modes = [m for m in MODES if row.get(m)]
            tags = [*RULES, *(k + "_point" for k in RULES), *modes]
            req = [(key + "-" + m, "", []) for m in tags]
            data = generate(folder, program, files[item["deck"]].decode(), req)
            for name, text in data.items():
                (folder / (name + ".raw")).write_bytes(text.encode())
            primary = regrade(folder, key, "original", root)
            require(primary["original_pass"], "did not reproduce original pass")
            for name in RULES:
                actual = waves(data[key + "-" + name + "_point"])
                target = (
                    10 ** (-3 / 20)
                    if name == "circuitci"
                    else abs(waves(data[key + "-weaver"])[0][1]) / 2**0.5
                )
                freq = float(Fraction(proof["cases"][key]["continuous"][name]["below_hz"]))
                require(
                    len(actual) == 1
                    and abs(actual[0][0] - freq) < 1e-9
                    and abs(actual[0][1]) < target,
                    "unconfirmed dip",
                )
            changes = {m: regrade(folder, key, m, root, key) for m in modes}
            require(
                all(v["decision"] == "fail" for v in changes.values()), "unconfirmed extra setting"
            )
            results[key] = dict(
                original=primary["original_pass"],
                both_early=True,
                amended={k: v["decision"] for k, v in changes.items()},
            )
            for name in data:
                (folder / (name + ".raw")).unlink()
            if i % 60 == 0:
                print(i + 1, key, flush=True)
    audit = dict(
        format="nullbench-spot-check/1", bank_id=digest(index), engine=engine, checks=results
    )
    put_once(root / "spot-audit.json", (canonical(audit) + "\n").encode())
    return audit


def verify(root=ROOT):
    index, files = store(root, True)
    proof = read(root / "spot-audit.json")
    d = read(root / "study.json")
    require(
        digest(index) == proof["bank_id"] and set(index["records"]) == set(proof["checks"]),
        "bad AC bank binding",
    )
    for k, r in proof["checks"].items():
        require(
            r
            == dict(
                original=True,
                both_early=True,
                amended={m: "fail" for m in MODES if d["records"][k].get(m)},
            ),
            "wrong AC bank replay",
        )
    return index, files


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--ngspice", type=Path)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    index, files = store(args.root, args.check)
    print(len(index["records"]), index["counts"], flush=True)
    if args.ngspice:
        execute(args.root, args.ngspice)
    if args.ngspice or args.check:
        verify(args.root)
