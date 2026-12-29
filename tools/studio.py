"""Assemble a single network-independent explorer from verified project evidence."""

from __future__ import annotations

import argparse
import base64
import gzip
import html as escape_html
import json
from pathlib import Path

from nullbench.adc import BASE, STEP, read_adc
from nullbench.design import delta, synthesize
from nullbench.forest import Response
from nullbench.model import Tone, canonical, digest, load_case, read, require
from nullbench.plan import compile_plan
from nullbench.rf import touchstone
from tools.microstrip import load as measured_lines
from tools.reserve import studies


def case_payload(d, r, path, analyses):
    spec, ref, nets = load_case(d)
    require(r["input_id"] == digest(d), "studio input differs from report")
    rows = {}
    suite = r["suite"]
    extras = {}
    for key, trial in analyses.items():
        extra = trial["suite"]
        extras[key] = dict(
            suite=extra,
            regression=canonical(compile_plan(d, extra)),
            time=sum(spec.cost(Tone(**t)) for t in extra["added"]),
            covers=len(trial.get("already_covered", {}))
            + sum("witness" in x for x in trial["builds"].values()),
            new=len(extra["added"]) - trial.get("preserved", 0),
            shared=trial["shared"],
        )
    require(
        extras["extension"]["suite"]["added"][: len(suite["added"])] == suite["added"],
        "studio prior lost",
    )
    for name, row in r["builds"].items():
        proof = row.get("proof")
        if not proof:
            proof = Response.from_net(nets[name]).certificate()
        w = row.get("witness")
        rows[name] = dict(
            net=nets[name],
            status=row["status"],
            P=proof["P_s"],
            Q=proof["Q_s"],
            change=delta(ref, nets[name]),
            agent=path[spec.name, name],
            after=row["after"],
            cheaper=row.get("cheaper_excluded"),
            ranges=proof.get("ranges"),
            witness=(
                {k: w[k] for k in ("hz", "recipe", "cost_us", "gain", "forest_gain")} if w else None
            ),
        )
        if w:
            rows[name]["plan"] = canonical(compile_plan(d, witness=Tone(w["hz"], w["recipe"])))
            strength = analyses["reserve"]["builds"][name]
            rows[name]["reserve"] = strength
            q = strength.get("witness")
            if q:
                rows[name]["strong_plan"] = canonical(
                    compile_plan(d, witness=Tone(q["hz"], q["recipe"]))
                )
    return dict(
        **extras,
        spec={**d["spec"], "title": escape_html.escape(spec.title)},
        control={"P": r["control"]["P_s"], "Q": r["control"]["Q_s"]},
        reference=ref,
        builds=rows,
        suite=suite,
        regression=canonical(compile_plan(d, suite)),
        adaptive=canonical(compile_plan(d, adaptive=True)),
        coverage=[x for x in r["selection"]["choices"] if x["selected"]],
    )


def sweep_payload():
    import math

    from tools.bandwidth import save_all
    from tools.crossing import ROOT, RULES, verify_locked
    from tools.crossing_spice import NAMES, waves

    d = read(ROOT / "study.json")
    report = read(ROOT / "audit.json")
    cover = save_all(check=True)
    selected = d["records"][d["selected"]]
    sources = verify_locked()
    result = dict(
        component=selected["parameters"],
        nominal=selected["nominal"],
        bounded=selected["bounded"],
        audit=report,
        total=d["population"],
        eligible=len(cover["cases"]),
        early=cover["counts"]["both_early"],
        weaverURL="https://github.com/mattpainter701/circuit-weaver/blob/"
        + sources["circuit-weaver"]["revision"]
        + "/docs/project-workflows.md#explicit-spice-testbenches",
        ciURL="https://github.com/lzbgt/circuitci/tree/"
        + sources["circuitci"]["revision"]
        + "/examples/good_generated_rc_lowpass_bode_observation",
        cover={k: cover[k] for k in ("nominal", "bounded")},
        plans={k: read(ROOT / (k + ".plan.json")) for k in ("nominal", "bounded")},
        batches={k: read(ROOT / (k + "-batches.json")) for k in ("nominal", "bounded")},
    )
    for batch in result["batches"].values():
        for entry in batch["parts"]:
            p = read(ROOT / entry["file"])
            require(p["id"] == entry["id"], "wrong split plan")
            result["plans"][entry["file"]] = p
    for name in NAMES:
        data = {}
        for rule in RULES:
            series = waves((ROOT / f"{name}-{rule}.raw").read_text())
            target = d["detail"][name]["first"][rule]
            data[rule] = dict(
                grid=[[f, 20 * math.log10(abs(g))] for f, g in series],
                first=(target["lo_hz"] + target["hi_hz"]) / 2,
                threshold=target["threshold"],
                audit=report["outcomes"][name][rule],
            )
        for probe in ("nominal", "bounded"):
            data[probe] = abs(waves((ROOT / f"{name}-{probe}.raw").read_text())[0][1])
        result[name] = data
    return result


def wave_payload():
    import struct

    from nullbench.model import decimation
    from nullbench.plan import FS, N
    from tools.transient import BASE, HERO
    from tools.transient_example import EXAMPLE
    from tools.transient_report import load

    engine, records, raw = load(BASE)
    summary = read(BASE / "summary.json")
    require(
        engine == summary["engine"] and digest(records) == summary["records_id"],
        "wrong transient observations",
    )
    buffers = {}
    for design in (HERO, EXAMPLE):
        outputs = {}
        for policy, x in summary["cases"]["ridge"][design]["probes"].items():
            h = x["tone"]["hz"]
            key = f"ridge-{design}-{h}"
            data = raw[key] if design == HERO else (BASE / "example" / (key + ".bin")).read_bytes()
            from tools.transient import signature

            require(signature(data) == records[key]["samples"], "wrong samples for lab")
            values = struct.unpack(f"<{2 * N}h", data)
            outputs[policy] = dict(
                hz=h,
                per_volt=8192,
                step_us=decimation(h) * 1e6 / FS,
                input=values[:N],
                output=values[N:],
                sha256=signature(data),
            )
        buffers[design] = outputs
    return dict(
        totals=summary["totals"],
        matched=summary["matched_outcomes"],
        settings=summary["settings"],
        original=HERO,
        example=EXAMPLE,
        signals=buffers,
        cases={
            k: {name: x["probes"] for name, x in items.items()}
            for k, items in summary["cases"].items()
        },
    )


def active_payload():
    from tools.active_freeze import ROOT

    req = read(ROOT / "summary.json")
    titles = {}
    suites = {}
    for name in req["families"]:
        titles[name] = read(ROOT / name / "input.json")["spec"]["title"]
        suites[name] = read(ROOT / name / "suite.json")
        require(suites[name]["added"] == req["families"][name]["added"], "active replay mismatch")
    return dict(report=req, titles=titles, suites=suites)


def collect(out):
    data = {
        n: read(out / (n + ".json"))
        for n in ("summary", "audit", "ngspice-summary", "adc", "rf", "incidents")
    }
    data["margins"] = {
        k: read(Path("output") / k / "summary.json") for k in ("reserve", "extension")
    }
    data["sensitivity"] = read("output/sensitivity.json")
    data["sweep"] = sweep_payload()
    data["finite"] = wave_payload()
    data["active"] = active_payload()
    data["shape"] = read("output/adc-shape.json")
    from tools.catalogue import build as reviewed_cases

    data["casebook"] = list(reviewed_cases(check=True)[1].values())
    from nullbench.nonlinear import replay as diode_study
    from tools.spectrum import replay as spectral_study

    raw = read("bench/archives/diodes/reductions.json")
    spectra = read("bench/archives/diodes/spectra.json")
    check = diode_study(raw)
    match = spectral_study(spectra)
    require(
        check == read("output/diodes.json") and match == read("output/spectrum.json"),
        "nonlinear summary changed",
    )
    data["diodes"] = dict(
        scope=check,
        analyzer=match,
        amplitudes=raw["records"],
        spectra=spectra["records"],
        plan=read("instruments/harmonics.json"),
    )
    data["evolution"] = read(out / "evolution/trajectory.json")
    data["stress"] = read(out / "resonators.json")
    data["box"] = read(out / "tolerance.json")
    data["boxplan"] = canonical(read(out / "plans/ridge-tolerance.plan.json"))
    data["economy"] = read(out / "economics.json")["totals"]
    data["external"] = read(out / "microstrip.json")
    data["transfer"] = read(out / "rf-transfer.json")
    data["rf_suites"] = read(out / "plans/rf-suites.json")
    root = Path("bench/archives")
    data["cards"] = read(root / "incidents.json")
    for k, contract in read(root / "rf" / "contracts.json").items():
        info = data["rf"]["cases"][k]
        info["contract"] = contract
        rows = touchstone(root / "rf" / contract["file"])
        info["points"] = [[x["hz"], round(x["s21_db"], 7), round(x["s12_db"], 7)] for x in rows]
    contract, lines = measured_lines()
    for filename, network in lines.items():
        record = data["external"]["cases"][filename]
        title = (
            filename.removesuffix(".s2p")
            .replace("trl_line_", "Line ")
            .replace("dut_stepline", "Stepped line")
            .replace("_", ".")
            .replace("mm", " mm")
        )
        tested = record["agents"].get("rational", [])
        bought = [x["retrieved_hz"] for x in tested[0]["path"]] if tested else []
        data["rf"]["cases"][filename] = dict(
            **record["target"],
            contract={**contract, "title": "Microstrip · " + title},
            through=True,
            attempted=bought,
            points=[[x["hz"], round(x["s21_db"], 7), round(x["s12_db"], 7)] for x in network],
        )
    adc = read_adc(root / "adc")
    raw = read(root / "adc" / "witness-rows.json")
    for n, rec in data["adc"]["records"].items():
        # The short windows let the user move the probe over the measured ramp.
        x0 = min(rec["added"]["duty"][0], rec["unadjusted"]["duty"][0]) - 240
        end = max(rec["added"]["duty"][1], rec["unadjusted"]["duty"][1]) + 241
        rec.update(origin=x0, groups=adc[n]["groups"][x0:end], raw=raw[n])
        rec["windows"] = [adc[n]["groups"][h - 80 : h + STEP + 81] for h in BASE]
        rec["hist"] = adc[n]["histogram"]
        rec["source"] = read(root / "adc" / "sources.json")[n]["source"]
    path = {}
    with gzip.open(out / "episodes.jsonl.gz", "rt") as f:
        for line in f:
            ep = json.loads(line)
            if ep["agent"] == "rational" and ep["mode"] == "ideal":
                path[ep["case"], ep["build"]] = ep["path"]
    cases = {}
    total = 0
    for f in sorted(Path("bench/specs").glob("*/*.json")):
        d = synthesize(read(f))
        r = read(out / "cases" / f.name)
        cases[f.stem] = case_payload(d, r, path, studies(Path("output"), d, r))
        total += sum("plan" in item for item in cases[f.stem]["builds"].values())
    require(
        total
        == data["ngspice-summary"]["counterexamples"]
        == data["audit"]["confirmed"]
        == data["summary"]["totals"]["counts"]["counterexample"],
        "inconsistent evidence",
    )
    data["cases"] = cases
    return data


def assemble(dest, results=Path("results"), custom=None):
    if custom is None and not Path("studio/fonts/PublicSans.ttf").is_file():
        # The source edition contains aggregate evidence and no bundled fonts.
        require(results == Path("results"), "the source edition uses its fixed reductions")
        from tools.showcase import build

        return build(dest)
    template = Path("studio/shell.html").read_text()
    css = Path("studio/lab.css").read_text()
    for font in ("PublicSans", "IBMPlexMono"):
        location = Path("studio/fonts", font + ".ttf")
        if custom is not None and not location.exists():
            css = "\n".join(line for line in css.splitlines() if "@@" + font + "@@" not in line)
            continue
        src = location.read_bytes()
        css = css.replace(
            "@@" + font + "@@", "data:font/ttf;base64," + base64.b64encode(src).decode()
        )
    if custom is not None:
        import re

        template = re.sub(
            r'<a href="#(?:converter|sweep|evidence|benchmark|method)"[^\n]+', "", template
        )
        template = (
            template.replace("Converter resolution", "Circuit evaluation")
            .replace(
                "The archived RP2040 sweeps pass five coarse tests. At two additional settings the median output stays at 511.",
                "The measurements below are simulated voltages for the supplied passive network.",
            )
            .replace(
                "The same results are available in results/adc.json.",
                "See report.json for the numeric evidence.",
            )
            .replace("inspect the recorded conversions", "inspect the circuit response")
        )
    js = Path("studio/lab.js").read_text()
    if custom is None:
        from tools.designer import bundle, payload

        body = collect(results)
        body["discovery"] = payload()
        template, css, js = bundle(template, css, js)
    else:
        body = custom
    evidence = canonical(body).replace("<", r"\u003c").replace("@@", r"\u0040\u0040")
    html = template.replace("@@CSS@@", css).replace("@@APP@@", js).replace("@@DATA@@", evidence)
    require("@@" not in html, "incomplete template")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(html)
    if custom is None:
        print(dest, dest.stat().st_size, "bytes")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dest", type=Path, default=Path("Nullbench.html"))
    p.add_argument("--results", type=Path, default=Path("results"))
    a = p.parse_args()
    assemble(a.dest, a.results)
