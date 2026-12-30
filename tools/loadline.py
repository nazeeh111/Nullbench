"""Find a load test using just measured phasors, or simulate a passive reference.

With no arguments, open build/loadline/Loadline.html after this command exits.
All operations are offline and disarmed. No raw capture is copied into a report.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path
from zipimport import zipimporter

from nullbench.model import decode, digest, require
from nullbench.netlist import parse as netlist
from nullbench.storage import put_once
from tools.load_bench import capture_index, history, import_run, replay
from tools.load_cases import discover
from tools.load_lab import analysis, demo_data, view
from tools.load_plan import exact_file, load, parse
from tools.load_session import session
from tools.load_showcase import corroborate, example, pretty, schedule

NAMES = ("resonance", "divider", "double", "unstable")


def file(path):
    return exact_file(path.parent, path.name)


def optional(path):
    return decode(file(path)) if path.exists() or path.is_symlink() else None


def release(root, files, *, check=False):
    """Preflight the full bundle before writing. A completion marker is written last."""
    require(not root.is_symlink() and (not root.exists() or root.is_dir()), "invalid output path")
    require(
        all(Path(k).name == k and k not in (".", "..", "manifest.json") for k in files),
        "unexpected path",
    )
    marker = dict(
        format="nullbench-load-export/1",
        files={k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
    )
    bundle = {**files, "manifest.json": pretty(marker)}
    if root.exists():
        current = set(root.iterdir())
        require(current <= {root / k for k in bundle}, "use a dedicated output directory")
    for k, v in bundle.items():
        path = root / k
        require(not path.is_symlink(), "symlink in output")
        if check or path.exists():
            require(
                path.is_file() and path.stat().st_size == len(v) and path.read_bytes() == v,
                f"missing or conflicting {path}",
            )
    if not check:
        for k, v in bundle.items():
            put_once(root / k, v)
    require(all((root / k).read_bytes() == v for k, v in bundle.items()), "export did not persist")
    return digest(marker)


def starter(name):
    spec, raw, _, domain, supplement = example(name)
    result = {"spec.json": pretty(spec), "readings.csv": raw.encode()}
    if domain:
        result["domain.json"] = pretty(domain)
    if supplement:
        result["additional.csv"] = supplement.encode()
    return result


def examples():
    if isinstance(__loader__, zipimporter):
        return {
            n: __loader__.get_data("example/" + n)
            for n in (
                "Loadline.html",
                "drift.json",
                "single.json",
                "divider-proof.json",
                "divider-suite.json",
                "fixture-check.json",
            )
        }
    data = demo_data()
    drift = data["cover"]
    result = {
        "Loadline.html": view(),
        "drift.json": pretty(drift),
        "single.json": pretty(data["labs"]["resonance"]["program"]),
        "divider-proof.json": pretty(data["labs"]["divider"]["evidence"]),
        "divider-suite.json": pretty(data["labs"]["divider"]["record"]["suite"]),
        "fixture-check.json": pretty(data["labs"]["unstable"]["evidence"]),
    }
    return result


def real_input(root):
    case = load(root)
    domain = optional(root / "domain.json")
    return case, domain


def simulate(args):
    if args.case:
        spec, raw, pair, domain, extra = example(args.case)
        note = {"kind": "generated-example", "name": args.case}
    else:
        require(
            args.input.suffix.lower() == ".cir",
            "expected passive reference.cir or measurement directory",
        )
        ref = netlist(file(args.input))
        spec, raw, pair, search = discover(ref, args.tones)
        domain, extra = None, None
        note = {"kind": "simulated-series-search", "search": search}
    return parse(spec, raw), domain, extra, pair, note


def work(args):
    imported = args.input is not None and args.input.is_dir()
    files = {}
    record = None
    drift = None
    prior = None
    if imported:
        case, domain = real_input(args.input)
        note = {"kind": "user-provided", "physical_confirmation": False}
        extra = file(args.follow_up) if args.follow_up else None
        pair = None
        if args.prior:
            prior = decode(file(args.prior))
            history(case.spec, prior)
    else:
        case, domain, extra, pair, note = simulate(args)
        files["simulation.json"] = pretty(dict(**note, circuits=pair))
    job = session(case, domain, extra)
    program = job["program"]
    if args.shift is not None:
        require(
            domain and "offers" in (job["forecast"] or {}),
            "drift schedule requires a consistent conditional forecast",
        )
        drift = schedule(case, domain, args.shift)
        files["drift.json"] = pretty(drift)
    if program:
        files["program.json"] = pretty(program)
        files["index.template.json"] = pretty(capture_index(program))
    if job["request"] and extra is None:
        files["request.json"] = pretty(job["request"])
    if args.emulate or args.confirm:
        require(program is not None, "no supported setting to confirm")
        record, suite, _ = corroborate(case, program, pair=pair, folders=args.confirm, prior=prior)
        files["confirmation.json"] = pretty(record)
        if suite:
            files["suite.json"] = pretty(suite)
    info = analysis(case, job, simulation=not imported, record=record, schedule=drift)
    files.update({"report.json": pretty(info), "Loadline.html": view(info)})
    if program:
        t = program["setting"]
        print(
            f"{program['basis']} · {t['hz']:,} Hz · {program['route'][1]['ohm']:,} ohm · "
            f"{program['recipe']['id']} · {program['price']['cost_us'] / 1000:.3f} ms modeled"
        )
    elif job["request"] and extra is None:
        print("Measure four states on both units at", job["request"]["hz"], "Hz · request.json")
    else:
        print(
            "No test issued ·",
            job["measurement"]["result"]["status"] if extra else job["report"]["status"],
        )
    if record:
        print(
            "Append-only suite ready" if record["promoted"] else "No suite change",
            "·",
            record["grades"][0]["source"],
        )
    if drift:
        r = drift["certificate"]
        print("Shift coverage", r["status"], "·", len(r["tests"]), "settings ·", r["cost_us"], "µs")
    return files


def recheck(args):
    case = load(args.input)
    suite = decode(file(args.replay))
    history(case.spec, suite)
    require(
        len(args.fresh) == len(suite["added"]),
        "supply --fresh PROGRAM FOLDER for every addition, in order",
    )
    sets = []
    for path, root in args.fresh:
        program = decode(file(path))
        sets.append((program, import_run(program, root)))
    result = replay(case, suite, sets)
    print("Replayed", len(suite["legacy"]), "installed and", len(sets), "added checks per device")
    print("Control", result["control"]["outcome"], "· suspect", result["dut"]["outcome"])
    return {
        "replay.json": pretty(
            dict(
                result=result,
                suite=digest(suite),
                inputs=case.identity(),
                records=[digest(v) for _, v in sets],
                physical_confirmation=False,
            )
        )
    }


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "input", type=Path, nargs="?", help="measurement directory or passive .cir reference"
    )
    p.add_argument(
        "--out", type=Path, help="dedicated output directory, reusable for identical results"
    )
    p.add_argument("--case", choices=NAMES, help="calculate one generated case")
    p.add_argument("--example", choices=NAMES, help="write editable synthetic input files")
    p.add_argument("--tones", type=int, nargs="+", help="integer Hz for a reference.cir search")
    p.add_argument("--follow-up", type=Path, help="CSV with the requested new frequency")
    p.add_argument("--shift", type=int, help="plan for ± this many ppm of common resonance drift")
    p.add_argument(
        "--emulate",
        action="store_true",
        help="synthesize two pairs of digitized records on a generated case",
    )
    p.add_argument(
        "--confirm",
        type=Path,
        nargs=2,
        metavar=("SITE_A", "SITE_B"),
        help="reduce two separate local waveform directories",
    )
    p.add_argument("--prior", type=Path, help="preserve the prior load suite during confirmation")
    p.add_argument("--replay", type=Path, help="recheck a saved load suite using new measurements")
    p.add_argument(
        "--fresh", type=Path, metavar=("PROGRAM", "FOLDER"), nargs=2, action="append", default=[]
    )
    p.add_argument(
        "--check", action="store_true", help="recompute and verify existing output without writing"
    )
    return p


def main(argv=None):
    p = parser()
    a = p.parse_args(argv)
    try:
        require(sum(map(bool, (a.example, a.case, a.input))) <= 1, "choose one input")
        imported = a.input is not None and a.input.is_dir()
        generated = a.case or (a.input and not imported)
        require(not a.emulate or generated, "emulation requires a generated case")
        require(not a.tones or (a.input and generated), "--tones requires a passive circuit")
        require(
            not (a.follow_up or a.confirm or a.replay) or imported, "use a measurement directory"
        )
        require(not a.prior or a.confirm, "--prior requires confirmation")
        require(not a.fresh or a.replay, "--fresh requires a suite")
        require(a.shift is None or a.input or a.case, "--shift requires a selected case")
        require(
            not a.replay or not (a.confirm or a.follow_up or a.shift is not None),
            "replay is a separate operation",
        )
        destination = a.out or Path("build") / (
            "loadline-" + (a.example or a.case or "analysis")
            if a.input or a.case or a.example
            else "loadline"
        )
        require(not a.input or destination.resolve() != a.input.resolve(), "keep inputs separate")
        if a.example:
            files = starter(a.example)
        elif a.replay:
            files = recheck(a)
        elif a.input or a.case:
            files = work(a)
        else:
            print("Preparing the offline demonstrations…", flush=True)
            files = examples()
        code = release(destination, files, check=a.check)
        print(
            "Verified" if a.check else "Ready",
            destination / ("Loadline.html" if "Loadline.html" in files else "manifest.json"),
        )
        print("Disarmed ·", code[:16])
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        csv.Error,
    ) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
