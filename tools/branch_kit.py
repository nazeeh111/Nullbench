"""Build all structural case, replay and instrument handoffs from verified records."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from nullbench.batches import check_batch
from nullbench.emulator import demonstration_profile
from nullbench.model import Tone, canonical, digest, read, require, spice
from nullbench.plan import compile_plan
from nullbench.rp import validate
from nullbench.search import replay
from nullbench.storage import decision_table
from tools.population import ROOT, inputs, keyset
from tools.variation import ROOT as ROBUST
from tools.variation import single


def serialized(obj):
    return (canonical(obj) + "\n").encode()


def selected_files():
    for path in [
        "output/enumeration/index.csv",
        "output/variation/index.csv",
        "output/schedule/summary.json",
        "output/installed/plans/index.json",
        "output/installed/discover.plan.json",
        "output/installed/repeat.plan.json",
        "output/installed/control.plan.json",
        "output/installed/upgraded.plan.json",
        "output/installed/proposed.suite.json",
        "output/installed/summary.json",
        "output/sequence/interior/case.json",
        "output/sequence/interior/four.suite.json",
        "output/sequence/interior/six.suite.json",
        "output/sequence/summary.json",
        "output/width/suite.json",
        "output/width/summary.json",
    ]:
        yield Path(path)
    for d in inputs():
        name = d["spec"]["name"]
        yield Path("results/suites") / (name + ".json")
        yield Path("output/installed/plans") / (name + ".plan.json")
        for kind, tags in [
            ("enumeration", ("joint", "retain")),
            ("variation", ("direct", "extend")),
            ("schedule", ("combined",)),
        ]:
            folder = Path("output") / kind / name
            for stem in tags:
                path = folder / (stem + "-batches.json")
                schedule, plans, suite = check_batch(path)
                q = folder / (stem + ".suite.json")
                require(read(q) == suite, "wrong full suite")
                yield path
                yield q
                for item in schedule["parts"]:
                    yield folder / item["file"]
        folder = Path("output/redesign") / name
        if (folder / "accepted.plan.json").exists():
            for label in ("accepted.plan.json", "case.json", "suite.json"):
                yield folder / label
            folder = Path("output/sequence") / name
            for label in [
                "candidate.cir",
                "reference.cir",
                "case.json",
                "before.json",
                "final.suite.json",
            ]:
                yield folder / label
            path = folder / "sequence-batches.json"
            schedule, _, suite = check_batch(path)
            require(suite == read(folder / "final.suite.json"), "changed sequence")
            yield path
            for item in schedule["parts"]:
                yield folder / item["file"]
    for demo in ("rc", "ridge"):
        root = Path("output/hunt") / demo
        record = read(root / "reports/003.json")
        directory = root / "runs" / record["run"]
        for p in [
            root / "reports/003.json",
            root / "reports/case-003.json",
            directory / "accepted.plan.json",
            directory / "suite.json",
        ]:
            yield p


def probe(data, key, prior, item):
    """Keep every prerequisite. Do not bake expected faulty values into a plan."""
    t = Tone(item["hz"], item["recipe"])
    patch = {**prior, "added": prior["added"] + [t.to_dict()]}
    p = compile_plan(data, patch)
    validate(p, demonstration_profile(p), False)
    require(
        replay(data, patch, data["builds"][key])["verdict"] == "fail"
        and p["fixed"][-1]["cost_us"] == item["cost_us"],
        "incorrect probe",
    )
    return p, patch


def members():
    published = set()
    for p in selected_files():
        require(
            p.is_file() and not p.is_symlink() and p not in published,
            "invalid scheduled artifact " + str(p),
        )
        if p.name.endswith(".plan.json"):
            command = read(p)
            validate(command, demonstration_profile(command), False)
        published.add(p)
        yield p.as_posix(), p.read_bytes()
    overview = io.StringIO()
    writer = csv.writer(overview, lineterminator="\n")
    writer.writerow(
        [
            "family",
            "build",
            "case",
            "before",
            "nominal_plan",
            "nominal_us",
            "eligibility",
            "tolerance_plan",
            "tolerance_us",
        ]
    )
    count = robust = 0
    for d in inputs():
        name = d["spec"]["name"]
        nom = decision_table((ROOT / name / "records.json.gz"))
        tol = decision_table((ROBUST / name / "certificates.json.gz"))
        require(
            digest(nom) == read(ROOT / name / "prices.json")["records_id"]
            and digest(tol) == read(ROBUST / name / "summary.json")["certificates"]
            and set(tol) == {k for k, z in nom.items() if "witness" in z},
            "unaligned instruments",
        )
        nets = keyset(d)
        old = d["old"]
        for key, q in sorted(tol.items()):
            data = single(d, key, nets[key])
            require(
                replay(data, old, nets[key])["verdict"] == "pass", "installed suite rejects case"
            )
            path = f"branches/{name}/{key}/"
            yield path + "case.json", serialized(data)
            w = nom[key]["witness"]
            yield path + "observation.json", serialized(dict(nominal=w, tolerance=q))
            tests = [Tone(**t) for t in old["legacy"] + old["added"]]
            for kind, record in [("nominal", w), ("tolerance", q["witness"])]:
                if not record:
                    continue
                plan, suite = probe(data, key, old, record)
                yield path + kind + ".plan.json", serialized(plan)
                yield path + kind + ".suite.json", serialized(suite)
                tests.append(Tone(record["hz"], record["recipe"]))
            yield path + "candidate.cir", spice(nets[key], tests).encode()
            yield path + "reference.cir", spice(d["reference"], tests).encode()
            writer.writerow(
                [
                    name,
                    key,
                    path + "case.json",
                    f"results/suites/{name}.json",
                    path + "nominal.plan.json",
                    w["cost_us"],
                    q["status"],
                    path + "tolerance.plan.json" if q["witness"] else "",
                    q["witness"]["cost_us"] if q["witness"] else "",
                ]
            )
            count += 1
            robust += int(q["witness"] is not None)
    require(
        count == read(ROOT / "summary.json")["totals"]["targets"]
        and robust == read(ROBUST / "summary.json")["profiles"]["direct"]["eligible"],
        "incomplete directory",
    )
    yield "branches/index.csv", overview.getvalue().encode()


def check(z):
    names = set()
    for name, expected in members():
        require(name not in names and z.read(name) == expected, "different branch export " + name)
        names.add(name)
    require(
        {n for n in z.namelist() if n.startswith("branches/")}
        == {k for k in names if k.startswith("branches/")},
        "extra branch data",
    )
    print("Bound structural exports", len(names), flush=True)
    return len(names)
