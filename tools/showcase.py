"""Build the offline lab from public, derived tables. No network or instruments."""

from __future__ import annotations

import argparse
import gzip
import re
from pathlib import Path

from nullbench.design import synthesize
from nullbench.model import canonical, decode, read, require
from nullbench.storage import put_once
from tools.designer import bundle, payload
from tools.reserve import studies
from tools.studio import active_payload, case_payload

TABLES = Path("output/derived")


def reductions(destination=TABLES):
    """Curate fitted paths and numerical statistics from the full local study."""
    from tools.studio import sweep_payload

    paths = {}
    with gzip.open("results/episodes.jsonl.gz", "rb") as f:
        for line in f:
            row = decode(line)
            if row["mode"] == "ideal" and row["agent"] == "rational":
                paths.setdefault(row["case"], {})[row["build"]] = row["path"]
    require(sum(map(len, paths.values())) == 807, "missing actions")
    results = read("results/microstrip.json")
    rf = read("results/rf-transfer.json")

    def success(row):
        return {k: [dict(found=r[0]["found"])] for k, r in row["agents"].items()}

    # Only retrospective aggregate statuses and wins. Exclude measured traces.
    external = dict(
        outcomes=results["outcomes"],
        cases={
            str(i): dict(target=dict(status=row["target"]["status"]), agents=success(row))
            for i, row in enumerate(results["cases"].values())
            if row["target"]["status"] == "application_miss"
        },
    )
    part = dict(
        families={
            str(i): dict(target=row["target"], agents=success(row))
            for i, row in enumerate(rf["families"].values())
            if row["target"] == "application_miss"
        }
    )
    for name, item in [
        ("probes", paths),
        ("sweep", sweep_payload()),
        ("transfer", part),
        ("external", external),
    ]:
        put_once(destination / (name + ".json"), (canonical(item) + "\n").encode())


def collect(*, pending=False):
    data = {
        key: read(Path("results") / (key + ".json"))
        for key in ("summary", "audit", "ngspice-summary")
    }
    data.update(
        active=active_payload(),
        shape=read("output/adc-shape.json"),
        economy=read("results/economics.json")["totals"],
        box=read("results/tolerance.json"),
        boxplan=canonical(read("results/plans/ridge-tolerance.plan.json")),
        finite={"signals": {}, "cases": {}},
        rf_suites=read("results/plans/rf-suites.json"),
        cases={},
        discovery=payload(allow_pending_scores=pending),
        ramp_url="https://github.com/kitanokitsune/rp2040adc_correction/tree/5bcc701254b4bac8d68173ec598c5dc6a48e2262/actual_adc_data",
    )
    for key in ("sweep", "transfer", "external"):
        data[key] = read(TABLES / (key + ".json"))
    by = read(TABLES / "probes.json")
    path = {(name, k): v for name, builds in by.items() for k, v in builds.items()}
    for p in sorted(Path("bench/specs").glob("*/*.json")):
        d = synthesize(read(p))
        report = read(Path("results/cases") / p.name)
        data["cases"][p.stem] = case_payload(d, report, path, studies(Path("output"), d, report))
    require(len(data["cases"]) == 11 and len(path) == 807, "incomplete demonstrations")
    data["schedule"] = read("output/schedule/summary.json")
    data["limitation"] = read("output/limit/summary.json")["totals"]
    return data


def app():
    """Reuse the same simulator, probe and grade handlers in both editions."""
    base = Path("studio/shell.html").read_text()
    style = "\n".join(
        s for s in Path("studio/lab.css").read_text().splitlines() if not s.startswith("@font-face")
    )
    js = Path("studio/lab.js").read_text()
    # A separate startup selects only pages backed by the released reductions.
    start = js.index("try {crossCheck();")
    js = js[:start] + "\n"
    js += Path("studio/showcase.js").read_text()
    base, style, js = bundle(base, style, js)
    js = js.replace("link(recs.rp2040adc1.source,", "link(evidence.ramp_url,")
    js = js.replace(
        '<a href="#converter">Two input levels</a>', '<a href="#tolerance">Design experiment</a>'
    )
    js = js.replace('<a href="#evidence">Other measurements</a>', '<a href="#method">Methods</a>')
    js = js.replace(
        '<a href="#converter">Try the smaller two-level experiment</a>',
        '<a href="#method">Measurement limits</a>',
    )
    js = js.replace("if(['','#tolerance','#designer'].includes(location.hash))render();", "")
    js = js.replace("if(['#width','#converter','#benchmark'].includes(location.hash))render();", "")
    js += "\nstartPublicLab();\n"
    base = base.replace(
        'href="#converter" title="Converter replay" aria-label="Converter replay"',
        'href="#width" title="Measured widths" aria-label="Measured widths"',
    )
    base = base.replace(
        'href="#evidence" title="Hardware archive" aria-label="Hardware archive"',
        'href="#cases" title="Structural cases" aria-label="Structural cases"',
    ).replace("<span>Archive</span>", "<span>Cases</span>")
    base = base.replace("Nullbench 1.0", "Nullbench · Source edition")
    base = base.replace("Converter resolution", "A failure between test points")
    base = re.sub(
        r"<p>The archived RP2040 sweeps.*?</p>",
        "<p>Open this local file with JavaScript enabled to inspect the circuit simulations and measured width comparison.</p>",
        base,
    )
    base = re.sub(
        r"<noscript>.*?</noscript>",
        "<noscript>See the repository README for offline commands and results.</noscript>",
        base,
    )
    return base, style, js


def build(dest, *, pending=False):
    body = collect(pending=pending)
    markup, css, js = app()
    doc = canonical(body).replace("<", r"\u003c").replace("@@", r"\u0040\u0040")
    page = markup.replace("@@CSS@@", css).replace("@@APP@@", js).replace("@@DATA@@", doc)
    require(
        "@@" not in page and page.count("<script") == 2 and "connect-src 'none'" in page,
        "unsafe output",
    )
    put_once(dest, page.encode())
    print("Open", dest.resolve(), "in a browser. Offline edition.", len(page.encode()), "bytes")
    return dest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("build/Nullbench.html"))
    opt = p.parse_args()
    build(opt.out)
