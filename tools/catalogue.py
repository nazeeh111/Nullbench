"""Evaluator's case index. Keep these labels out of an agent's observations."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from nullbench.model import canonical, digest, read, require
from nullbench.storage import put_once
from tools.active_freeze import ROOT as ACTIVE
from tools.crossing import ROOT as CROSS
from tools.crossing_bank import FILE
from tools.package import safe, sha

OUT = Path("output")
KIT = OUT / "Nullbench-instruments.zip"
CAT = OUT / "casebook.csv"
SUMMARY = OUT / "casebook.json"
FIELDS = (
    "case_id",
    "evidence",
    "cohort",
    "original",
    "outcome",
    "confirmation",
    "experiment",
    "repeat_us",
    "bounded",
    "bounded_us",
    "plan_scope",
    "report",
    "record_sha256",
)


def label(w):
    return f"{w['hz']} Hz {w['recipe']}" if w else ""


def row(
    key,
    kind,
    group,
    original,
    status,
    confirmation,
    record,
    report,
    experiment="",
    scope="",
    nominal=None,
    strong=None,
):
    return dict(
        case_id=key,
        evidence=kind,
        cohort=group,
        original=original,
        outcome=status,
        confirmation=confirmation,
        experiment=experiment or label(nominal),
        repeat_us=nominal["cost_us"] if nominal else "",
        bounded=label(strong),
        bounded_us=strong["cost_us"] if strong else "",
        plan_scope=scope,
        report=str(report),
        record_sha256=digest(record),
    )


def records():
    for track, root in (("passive", Path("results")), ("active", ACTIVE)):
        passive = track == "passive"
        summary = read(root / "summary.json")
        for family, stats in summary["cases" if passive else "families"].items():
            path = root / "cases" / (family + ".json") if passive else root / family / "proof.json"
            data = read(path)
            choices = read(OUT / "reserve/cases" / (family + ".json"))["builds"] if passive else {}
            for name, r in data["builds"].items():
                key = f"{track}/{family}/{name}"
                status = r["status"]
                previous = {"legacy_uncertain": "uncertain", "legacy_failure": "fail"}.get(
                    status, "pass"
                )
                w = r.get("witness")
                scope = (
                    "passive spot" if passive and w else "simulation only" if not passive else ""
                )
                yield row(
                    key,
                    "model",
                    stats.get("split", "active transfer"),
                    previous,
                    status,
                    "ngspice and exhaustive cross-check" if w else "grid grade",
                    r,
                    path,
                    scope=scope,
                    nominal=w,
                    strong=choices.get(name, {}).get("witness"),
                )

    d = read(CROSS / "study.json")
    bank = read(CROSS / FILE)
    for name, r in d["records"].items():
        k = "sweep/" + name
        old = "fail" if r["state"] == "legacy_blocked" else "pass"
        record = bank["records"].get(name)
        status = "legacy_blocked" if old == "fail" else "neither_early"
        scope = ""
        if record:
            status = "both_early"
            if not r["nominal"]:
                scope = "fractional simulation only"
            elif "nominal" in record["plans"]:
                scope = "supplemental gain only"
            else:
                scope = "withheld, 1 kHz overlap"
        yield row(
            k,
            "model",
            "published example grids",
            old,
            status,
            "ngspice dip and continuous test" if record else "grid replay",
            r,
            CROSS / "study.json",
            scope=scope,
            nominal=r.get("nominal"),
            strong=r.get("bounded"),
        )

    for name, r in read("results/adc.json")["records"].items():
        failed = r["added"]["decision"] == "fail"
        require(all(x["decision"] == "pass" for x in r["legacy"]), "coarse ADC result changed")
        yield row(
            "adc/" + name,
            "archived measurement",
            r["split"],
            "pass",
            "plateau" if failed else r["added"]["decision"],
            "two groups on one PWM ramp",
            r,
            "results/adc.json",
            "PWM " + " to ".join(map(str, r["added"]["duty"])),
            "Pico fixture" if name.startswith("rp2040") else "comparison",
        )

    for track, source in (("rf", "results/rf.json"), ("lines", "results/microstrip.json")):
        for name, item in read(source)["cases"].items():
            r = item.get("target", item)
            old = "pass" if all(v["decision"] == "pass" for v in r["legacy"]) else "blocked"
            point = r.get("witness")
            yield row(
                track + "/" + name,
                "archived measurement",
                "development" if track == "rf" else "transfer",
                old,
                r["status"],
                "two directions, one setup",
                item,
                source,
                str(point["hz"]) + " Hz" if point else "",
                "file replay",
            )
    other = read("output/spectrum.json")
    for name, r in read("output/diodes.json")["cases"].items():
        support = other["cases"][name]["result"]
        cohort = "intended substitution" if name.endswith("/1f-1r") else "deliberate change"
        yield row(
            "diode/" + name,
            "archived measurement",
            cohort,
            r["legacy"],
            r["status"],
            "same-bench spectrum " + support,
            r,
            "output/diodes.json",
            ("regrade " + r["witness"]) if r["witness"] else "",
            "file replay",
        )
    for name, card in read("bench/archives/incidents.json").items():
        yield row(
            "incident/" + name,
            "published incident",
            "retrospective",
            "reconstructed",
            "documented",
            "manufacturer and external account",
            card,
            "bench/archives/incidents.json",
            scope="source review",
        )


def build(check=False):
    table = io.StringIO()
    out = csv.DictWriter(table, fieldnames=FIELDS, lineterminator="\n")
    out.writeheader()
    counts = defaultdict(Counter)
    details = {}
    for item in sorted(records(), key=lambda x: x["case_id"]):
        key = item["case_id"]
        require(key not in details and Path(item["report"]).is_file(), "invalid entry")
        require(
            all(not str(v).startswith(("=", "+", "-", "@", "\t", "\r")) for v in item.values()),
            "unsafe spreadsheet cell",
        )
        details[key] = item
        counts[key.split("/")[0]][item["outcome"]] += 1
        out.writerow(item)
    content = table.getvalue().encode()
    stats = dict(
        format="nullbench-casebook/1",
        scope="reviewer index, separate cohorts, overlapping evidence",
        rows=len(details),
        csv_sha256=hashlib.sha256(content).hexdigest(),
        groups={k: dict(v) for k, v in counts.items()},
    )
    require(len(details) == 1725 and len(counts) == 8, "missing track")
    if not check:
        put_once(CAT, content)
        put_once(SUMMARY, (canonical(stats) + "\n").encode())
    require(
        CAT.read_bytes() == content and stats == read(SUMMARY),
        "casebook does not match source data",
    )
    return stats, details


def export(item, folder):
    key = item["case_id"]
    track, tail = key.split("/", 1)
    family, _, name = tail.partition("/")
    files = {}

    def include(path, alias=None):
        p = Path(path)
        require(p.is_file() and not p.is_symlink(), "missing original asset")
        files[alias or p.name] = p.read_bytes()

    def document(path, data):
        files[path] = (canonical(data) + "\n").encode()

    report = read(item["report"])
    with zipfile.ZipFile(KIT) as pack:

        def bench(name):
            safe(name)
            files["instruments/" + name] = pack.read(name)

        if track in ("passive", "active"):
            primary = report["builds"][name]
            document("proof.json", primary)
            document("suite.json", report["suite"])
            if track == "passive":
                from nullbench.design import synthesize

                src = Path("bench/specs") / item["cohort"] / (family + ".json")
                data = synthesize(read(src))
                document("case.json", {**data, "builds": {name: data["builds"][name]}})
                command = json.loads(pack.read("index.json"))[family].get(name)
                if command:
                    document("tests.json", command)
                    for v in (command, command["reserve"], command["clearance"]):
                        for k in ("plan", "deck"):
                            if v.get(k):
                                bench(v[k])
                    for label in ("regression", "extension"):
                        bench(f"plans/{family}-{label}.plan.json")
            else:
                base = ACTIVE / family
                for k in ("reference", name):
                    include(base / "decks" / (k + ".cir"))
                saved = read(base / "samples.json")
                document("samples.json", {k: saved[k] for k in ("reference", name)})
                include(base / "input.json")
        elif track == "sweep":
            primary = report["records"][tail]
            bank = read(CROSS / FILE)["records"].get(tail)
            document("design.json", primary)
            document("external-check.json", read(CROSS / "census/replay.json")["rows"][tail])
            if bank:
                document("admission.json", bank)
                bench(bank["deck"])
                for v in bank["plans"].values():
                    bench(v["file"])
            include("docs/CROSSING.md")
        elif track == "adc":
            primary = report["records"][tail]
            document("policy.json", report["policy"])
            document("readings.json", primary)
            document("raw-groups.json", read("bench/archives/adc/witness-rows.json")[tail])
            document("sine-comparison.json", read("output/adc-shape.json")["devices"][tail])
        elif track in ("rf", "lines"):
            primary = report["cases"][tail]
            document("observations.json", primary)
            series = read("results/plans/rf-suites.json")
            if track == "rf":
                root = Path("bench/archives/rf")
                include(root / read(root / "contracts.json")[tail]["file"])
                include(root / "COPYING")
                document("tests.json", series["isolation" if tail == "compensated" else tail])
            else:
                root = Path("bench/archives/microstrip")
                for f in (tail, "trl_line_0_0mm.s2p", "LICENSE"):
                    include(root / f)
                document("tests.json", series["microstrip"])
            document("source.json", read(root / "sources.json"))
        elif track == "diode":
            primary = report["cases"][tail]
            document("scope.json", primary)
            document("spectrum.json", read("output/spectrum.json")["cases"][tail])
            document("suite.json", report["suites"][family])
            if tail == "in-T10-L10-D00/1f-1r":
                include("instruments/harmonics.json")
        else:
            require(track == "incident", "unknown track")
            primary = report[tail]
            document("incident.json", primary)
            document("review.json", read("results/incidents.json")["cases"][tail])
    require(digest(primary) == item["record_sha256"], "unmatched source")
    manifest = dict(
        format="nullbench-case-handoff/1",
        entry=item,
        scope="Review only. See source kit and bench guide. Never substitute for calibration or live replication.",
        files={p: sha(b) for p, b in sorted(files.items())},
    )
    document("manifest.json", manifest)
    require(
        not folder.exists() or (folder.is_dir() and not folder.is_symlink()), "expected a folder"
    )
    # Reject a conflicting destination before writing any assets.
    for path, content in files.items():
        safe(path)
        p = folder / path
        require(all(not parent.is_symlink() for parent in p.parents), "unexpected output link")
        require(
            not p.exists() or (p.is_file() and not p.is_symlink() and p.read_bytes() == content),
            "conflicting export",
        )
    for name, content in files.items():
        put_once(folder / name, content)
    require(all((folder / k).read_bytes() == v for k, v in files.items()), "bad handoff")
    return manifest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--build", action="store_true", help="create the reviewer index from the frozen data"
    )
    p.add_argument("--case", help="exact case_id from the CSV")
    p.add_argument("--out", type=Path, help="write one case bundle without connecting to hardware")
    a = p.parse_args()
    if a.out and not a.case:
        p.error("--out requires --case")
    summary, rows = build(not a.build)
    if a.case and a.case not in rows:
        p.error("case not found")
    if a.out:
        print(canonical(export(rows[a.case], a.out)))
    else:
        print(canonical(rows[a.case] if a.case else summary))
