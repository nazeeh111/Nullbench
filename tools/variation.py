"""Re-evaluate confirmed structural failures over a continuous RLC tolerance box."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
from collections import Counter
from pathlib import Path

from nullbench.model import Spec, Tone, canonical, digest, read, require
from nullbench.search import replay
from nullbench.storage import decision_table, put_once
from tools.bandwidth import batches
from tools.branch_box import Errors, Port, assess
from tools.closure import previous_cases
from tools.covering import optimize, verify
from tools.hunt import save_checked
from tools.population import ROOT as GRID
from tools.population import inputs, keyset
from tools.portproof import network_port

ROOT = Path("output/variation")
CACHE = Path(".work/branch-tolerance")


def freeze():
    cohort = read("output/redesign/summary.json")
    expected = dict(
        format="nullbench-branch-tolerance/1",
        protocol=hashlib.sha256(Path("docs/VARIATION.md").read_bytes()).hexdigest(),
        cohort=digest(cohort),
    )
    require(read("bench/variation-lock.json") == expected, "altered variation protocol")
    return cohort


def single(d, key, net):
    return dict(format="nullbench/1", spec=d["spec"], reference=d["reference"], builds={key: net})


def contains(record, test):
    return any(
        q["recipe"] == test["recipe"] and q["lo"] <= test["hz"] <= q["hi"]
        for q in record["intervals"]
    )


def as_ranges(s, intervals):
    return {
        r.name: sorted([[q["lo"], q["hi"], "fail"] for q in intervals if q["recipe"] == r.name])
        for r in s.recipes
    }


def summary_for(record, nominal):
    return dict(
        status=record["status"],
        guaranteed_prior=record["guaranteed_prior"],
        installed=record["installed"],
        intervals=record["intervals"],
        witness=record["witness"],
        admissible_commands=record["admissible_commands"],
        nominal=nominal,
        robust_at_nominal=contains(record, nominal),
    )


def check_records(s, d, nets, nominal, rows):
    require(rows.keys() == nominal.keys(), "missing tolerance data")
    for key, r in rows.items():
        spans = as_ranges(s, r["intervals"])
        count = 0
        for name, bands in spans.items():
            last = 0
            for a, b, _ in bands:
                require(
                    last < a <= b and s.band(a).lo < a and b < s.band(a).hi, "misaligned window"
                )
                last = b
                count += b - a + 1
        require(
            count == r["admissible_commands"]
            and r["nominal"] == nominal[key]
            and r["robust_at_nominal"] == contains(r, nominal[key]),
            "window count or price changed",
        )
        require(
            [q["hz"] for q in r["installed"]]
            and sorted(Tone(q["hz"], q["recipe"]) for q in r["installed"])
            == sorted(Tone(**t) for t in d["old"]["legacy"] + d["old"]["added"]),
            "installed test changed",
        )
        require(
            r["guaranteed_prior"]
            == all(
                v[a] is None
                for v in r["installed"]
                for a in ("installed_exception_hz", "control_exception_hz")
            ),
            "prior status changed",
        )
        if not count:
            require(r["status"] == "no_command" and r["witness"] is None, "spurious recommendation")
            continue
        w = r["witness"]
        t = min((Tone(q["hi"], q["recipe"]) for q in r["intervals"]), key=s.key)
        require(
            (w["hz"], w["recipe"], w["cost_us"]) == (t.hz, t.recipe, s.cost(t))
            and w["cost_us"] >= nominal[key]["cost_us"]
            and r["status"] == ("guaranteed" if r["guaranteed_prior"] else "conditional"),
            "incorrect best test",
        )
        item = single(d, key, nets[key])
        expanded = {**d["old"], "added": [*d["old"]["added"], t.to_dict()]}
        require(
            replay(item, expanded, nets[key])["verdict"] == "fail"
            and replay(item, expanded, d["reference"])["verdict"] == "pass",
            "proposed test did not transfer to nominal network",
        )


def compute(s, d, nets, nominal, cache=None):
    p = Port(network_port(d["reference"]))
    keys = sorted(nominal)
    rows = {}
    header = dict(
        source=hashlib.sha256(Path("tools/branch_box.py").read_bytes()).hexdigest(),
        input_id=digest(d),
        errors=vars(Errors()),
        price_id=digest(nominal),
    )
    for i in range(0, len(keys), 32):
        group = keys[i : i + 32]
        req = digest([header, group])
        dest = cache / s.name / f"{i:05}.json" if cache else None
        if dest and dest.exists():
            previous = read(dest)
            found = previous["data"]
            require(
                previous["request"] == req
                and previous["id"] == digest(found)
                and set(found) == set(group),
                "different branch proof cache",
            )
        else:
            found = {}
            for k in group:
                cert = assess(single(d, k, nets[k]), k, d["old"], port=p)
                found[k] = summary_for(cert, nominal[k])
            if dest:
                save_checked(dest, dict(request=req, id=digest(found), data=found), False)
        rows.update(found)
        if len(rows) % 96 == 0:
            print(s.name, len(rows), flush=True)
    return rows


def upgrade(d, s, folder, rows, base, name, check):
    candidates = {key for key, row in rows.items() if row["witness"]}
    prior = base["legacy"] + base["added"]
    saved = {k for k in candidates if any(contains(rows[k], t) for t in prior)}
    needed = candidates - saved
    spans = {k: as_ranges(s, rows[k]["intervals"]) for k in needed}
    cover_path = folder / (name + ".cover.json")
    proof = read(cover_path) if check else optimize(s, spans, needed)
    verify(d["spec"], spans, needed, proof)
    suite = {**base, "added": base["added"] + proof["tests"]}
    tests = suite["legacy"] + suite["added"]
    require(len(set(Tone(**t) for t in tests)) == len(tests), "duplicate addition")
    require(all(any(contains(rows[k], t) for t in tests) for k in candidates), "missed branch")
    save_checked(cover_path, proof, check)
    save_checked(folder / (name + ".suite.json"), suite, check)
    plans = {}
    case = single(d, "control", d["reference"])
    for path, body in batches(case, s, suite, name):
        save_checked(folder / path, body, check)
        plans[path] = digest(body)
    return dict(
        eligible=len(candidates),
        saved=len(saved),
        new_tests=len(proof["tests"]),
        new_us=proof["minimum_us"],
        basis=len(proof["basis"]),
        suite_id=digest(suite),
        cover_id=digest(proof),
        plans=plans,
        prior_catalogue=previous_cases(s, suite),
    )


def family(d, root=ROOT, cache=CACHE, check=False, full=False):
    cohort = freeze()
    s = Spec.parse(d["spec"])
    src = GRID / s.name
    all_rows = decision_table((src / "records.json.gz"))
    prices = read(src / "prices.json")
    require(digest(all_rows) == prices["records_id"], "stale results")
    nominal = {k: q["witness"] for k, q in all_rows.items() if "witness" in q}
    parent = read(src / "joint.suite.json")
    require(
        digest(parent) == prices["joint"]["suite_id"]
        and parent["legacy"] == d["old"]["legacy"]
        and parent["added"][: len(d["old"]["added"])] == d["old"]["added"],
        "different proposed extension",
    )
    nets = keyset(d)
    folder = root / s.name
    path = folder / "certificates.json.gz"
    if check:
        rows = decision_table(path)
        if full:
            require(rows == compute(s, d, nets, nominal, None), "recomputed bounds differ")
    else:
        rows = compute(s, d, nets, nominal, cache)
    check_records(s, d, nets, nominal, rows)
    if not check:
        if not path.exists():
            put_once(path, gzip.compress(canonical(rows).encode(), compresslevel=9, mtime=0))
        require(decision_table(path) == rows, "changed certificates")
    pilot = cohort["records"][s.name].get("alternative")
    if pilot:
        case = read(Path("output/redesign") / s.name / "case.json")
        require(digest(case) == digest(single(d, pilot, nets[pilot])), "different selected design")
        row = assess(case, pilot, d["old"])
        require(
            summary_for(row, nominal[pilot]) == rows[pilot],
            "screened case has different certificate",
        )
        first = read(Path("output/redesign") / s.name / "suite.json")["added"][-1]
        row.update(original_command=first, original_works=contains(row, first))
        save_checked(folder / "screened.json", row, check)
    modes = {
        "direct": upgrade(d, s, folder, rows, d["old"], "direct", check),
        "extend": upgrade(d, s, folder, rows, parent, "extend", check),
    }
    report = dict(
        family=s.name,
        targets=len(rows),
        grid_prices=digest(prices),
        certificates=digest(rows),
        nominal_survives=sum(t["robust_at_nominal"] for t in rows.values()),
        conditions=dict(Counter(t["status"] for t in rows.values())),
        guaranteed_prior=sum(t["guaranteed_prior"] for t in rows.values()),
        screened=pilot,
        **modes,
    )
    save_checked(folder / "summary.json", report, check)
    print(
        s.name,
        report["conditions"],
        [(k, m["new_tests"], m["new_us"]) for k, m in modes.items()],
        flush=True,
    )
    return report


def collect(root=ROOT, check=False):
    freeze()
    items = {}
    totals = Counter()
    modes = {k: Counter() for k in ("direct", "extend")}
    selected = {}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        [
            "family",
            "variant",
            "prior_guaranteed",
            "status",
            "nominal_hz",
            "nominal_us",
            "original_still_decisive",
            "recommended_hz",
            "profile",
            "price_us",
            "premium_us",
            "valid_commands",
        ]
    )
    for d in inputs():
        name = d["spec"]["name"]
        folder = root / name
        r = read(folder / "summary.json")
        rows = decision_table((folder / "certificates.json.gz"))
        require(
            r["certificates"] == digest(rows)
            and r["grid_prices"] == digest(read(GRID / name / "prices.json")),
            "changed tolerance records",
        )
        items[name] = r
        for mode in modes:
            modes[mode].update({k: n for k, n in r[mode].items() if type(n) is int})
        totals.update(r["conditions"])
        totals.update({k: r[k] for k in ("targets", "nominal_survives", "guaranteed_prior")})
        if r["screened"]:
            item = read(folder / "screened.json")
            require(item["alternative"] == r["screened"], "changed selected case")
            selected[name] = item
        for k, b in sorted(rows.items()):
            w = b["witness"] or {}
            n = b["nominal"]
            writer.writerow(
                [
                    name,
                    k,
                    b["guaranteed_prior"],
                    b["status"],
                    n["hz"],
                    n["cost_us"],
                    b["robust_at_nominal"],
                    w.get("hz", ""),
                    w.get("recipe", ""),
                    w.get("cost_us", ""),
                    w["cost_us"] - n["cost_us"] if w else "",
                    b["admissible_commands"],
                ]
            )
    require(
        len(selected) == 10
        and totals["targets"] == read(GRID / "summary.json")["totals"]["targets"],
        "incomplete tolerance study",
    )
    table = out.getvalue().encode()
    if not check:
        put_once(root / "index.csv", table)
    require((root / "index.csv").read_bytes() == table, "different index")
    report = dict(
        format="nullbench-tolerances/1",
        families=items,
        selected=selected,
        totals=dict(totals),
        profiles={k: dict(m) for k, m in modes.items()},
    )
    save_checked(root / "summary.json", report, check)
    print(report["totals"], report["profiles"], flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--cache", type=Path, default=CACHE)
    p.add_argument("--family", nargs="+")
    p.add_argument("--check", action="store_true")
    p.add_argument(
        "--full", action="store_true", help="in check mode also recompute every tolerance interval"
    )
    a = p.parse_args()
    byname = {q["spec"]["name"]: q for q in inputs()}
    which = a.family or list(byname)
    require(
        len(set(which)) == len(which) and set(which) <= byname.keys(), "duplicate or unknown family"
    )
    for name in which:
        family(byname[name], a.out, a.cache, a.check, a.full)
    if a.family is None:
        collect(a.out, a.check)
