"""Command line and agent protocol. All commands except capture are disconnected."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from . import __version__
from .agent import POLICIES, Session
from .design import synthesize
from .emulator import Emulated, demonstration_profile
from .field import fixed_from_capture, load_suite, publish_extension
from .journal import initial, inspect, strengthen
from .model import (
    Tone,
    canonical,
    decode,
    digest,
    load_case,
    read,
    require,
    save,
    spice,
)
from .netlist import ingest
from .plan import compile_plan, compile_search, verify_plan
from .reserve import reserve
from .rf import evaluate_network, touchstone
from .rp import arm_code, capture, confirm, inspect_capture
from .sandbox import oracle
from .search import analyze, replay


def casefile(path):
    d = read(path)
    if d.get("format") == "nullbench-space/1":
        d = synthesize(d)
    load_case(d)
    return d


def design(data, name):
    if name == "reference":
        return data["reference"]
    require(name in data["builds"], "unknown design, list IDs with the builds command")
    return data["builds"][name]


def short_report(report):
    statuses = Counter(r["status"] for r in report["builds"].values())
    return dict(
        contract=report["contract"],
        evidence="model",
        builds=len(report["builds"]),
        counts=dict(statuses),
        added=report["suite"]["added"],
        modeled_us=report["selection"]["total_us"],
    )


def export(data, report, folder):
    """Create readable, individual regression and counterexample plans."""
    folder = Path(folder)
    require(not folder.exists(), "choose a new export directory")
    s, ref, nets = load_case(data)
    folder.mkdir(parents=True)
    save(folder / "case.json", data)
    save(folder / "report.json", report)
    suite = report["suite"]
    save(folder / "suite.json", suite)
    save(folder / "regression.plan.json", compile_plan(data, suite))
    save(folder / "adaptive.plan.json", compile_plan(data, adaptive=True))
    tests = (*s.legacy, *(Tone(**t) for t in suite["added"]))
    (folder / "control.cir").write_text(spice(ref, tests))
    for name, item in report["builds"].items():
        if "witness" not in item:
            continue
        w = item["witness"]
        t = Tone(w["hz"], w["recipe"])
        save(folder / "witnesses" / (name + ".plan.json"), compile_plan(data, witness=t))
        (folder / "witnesses" / (name + ".cir")).write_text(spice(nets[name], [*tests, t]))
    require(read(folder / "report.json") == report, "export failed readback")
    verify_plan(read(folder / "regression.plan.json"))


def export_reserve(data, report, folder):
    """Export the stronger feasibility study independently of adopted history."""
    folder = Path(folder)
    require(not folder.exists(), "choose a new reserve directory")
    folder.mkdir(parents=True)
    save(folder / "case.json", data)
    save(folder / "report.json", report)
    save(folder / "suite.json", report["suite"])
    plan = compile_plan(data, report["suite"])
    verify_plan(plan)
    save(folder / "regression.plan.json", plan)
    for name, item in report["builds"].items():
        if "witness" not in item:
            continue
        w = item["witness"]
        plan = compile_plan(data, witness=Tone(w["hz"], w["recipe"]))
        save(folder / "witnesses" / (name + ".plan.json"), plan)
        verify_plan(read(folder / "witnesses" / (name + ".plan.json")))
    require(read(folder / "report.json") == report, "reserve export changed")


def communicate(session, source, sink):
    """Bounded JSON-lines service. Accept decisions as data, never as code."""
    while True:
        print(canonical(session.state()), file=sink, flush=True)
        if session.outcome != "open":
            return
        line = source.readline(4097)
        require(0 < len(line) <= 4096 and line.endswith("\n"), "missing or oversized action")
        item = decode(line)
        if item == {"stop": True}:
            require(type(item["stop"]) is bool, "invalid stop")
            session.step(None)
        else:
            require(
                type(item) is dict and item.keys() == {"hz", "recipe"}, "expected hz and recipe"
            )
            session.step(Tone(**item))


def parser():
    p = argparse.ArgumentParser(
        prog="nullbench",
        description="Search, verify and preserve analog acceptance counterexamples.",
    )
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    def action(key, help, fields):
        q = sub.add_parser(key, help=help)
        for field in fields.split():
            q.add_argument(field)
        return q

    q = action("import-spice", "construct a case from passive primitive lists", "spec reference")
    q.add_argument("candidates", nargs="+")
    action("builds", "list the expanded design IDs", "case")
    q = action("analyze", "certify a case and optionally export all instrument tests", "case")
    q.add_argument("--out", type=Path)
    q.add_argument("--full", action="store_true")
    q = action("reserve", "certify probes under reading error and one hertz of detuning", "case")
    q.add_argument("--prior", help="keep existing tests and minimize additional robust coverage")
    q.add_argument("--out", type=Path)
    q.add_argument("--full", action="store_true")
    q = action("strengthen", "append the minimum new tests to a local history", "case history")
    q.add_argument("--expect")
    q = action("history", "reconstruct and verify all acceptance generations", "history")
    q.add_argument("--expect")
    q = action(
        "check", "grade one circuit, optionally using a saved suite or history", "case build"
    )
    g = q.add_mutually_exclusive_group()
    g.add_argument("--suite")
    g.add_argument("--history")
    q.add_argument("--expect")
    q = action("search", "run the blind agent on a simulated design", "case build")
    q.add_argument("--policy", choices=POLICIES, default="rational")
    q.add_argument("--seed", type=int, default=17)
    q.add_argument("--noise", action="store_true")
    q = action("arena", "serve one blind JSON-lines episode on standard input/output", "case build")
    q.add_argument("--noise-seed", type=int)
    q = action(
        "propose", "compile a fixed plan from an adaptive instrument capture", "case capture"
    )
    q.add_argument("--prior")
    q = action(
        "promote", "append one independently replicated instrument regression", "case destination"
    )
    q.add_argument("--prior")
    q.add_argument("runs", nargs=4)
    q = action(
        "discover-plan",
        "compile a disarmed search with all currently installed prerequisites",
        "case",
    )
    q.add_argument("--prior", help="previously installed suite or field extension")
    q.add_argument("--max-calls", type=int, help="reduce the safe maximum of eight purchases")
    action("plan", "read and validate a compiled hardware plan", "plan")
    action("emulate", "record and replay a synthetic waveform run", "case build plan out")
    action("prepare", "validate a site profile and print its arming code offline", "plan profile")
    q = action(
        "capture",
        "run a reviewed passive-fixture plan on an explicitly identified device",
        "plan profile out",
    )
    q.add_argument("--arm", required=True)
    action("readback", "refit all waveforms and verify a saved capture", "capture")
    q = action("confirm", "require two distinct lab and control pairs", "")
    q.add_argument("runs", nargs=4)
    q = action("rf", "grade a two-port measurement under a supplied RF mask", "file contracts key")
    return p


def execute(a):
    c = a.command
    if hasattr(a, "case"):
        d = casefile(a.case)
        s, ref, nets = load_case(d)
    if hasattr(a, "build"):
        net = design(d, a.build)
    if c == "import-spice":
        return ingest(a.spec, a.reference, a.candidates)
    if c == "discover-plan":
        prior = load_suite(a.prior) if a.prior else initial(d)
        plan = compile_search(d, prior, max_calls=a.max_calls)
        from .rp import validate

        validate(plan, demonstration_profile(plan), False)
        return plan
    if c == "builds":
        return ["reference", *sorted(nets)]
    if c == "analyze":
        report = analyze(d)
        if a.out:
            export(d, report, a.out)
        return report if a.full else short_report(report)
    if c == "reserve":
        result = reserve(d, prior=load_suite(a.prior) if a.prior else None)
        if a.out:
            export_reserve(d, result, a.out)
        return (
            result
            if a.full
            else dict(
                evidence="model under bounded error",
                contract=s.name,
                counts=dict(Counter(v["status"] for v in result["builds"].values())),
                nominal_findings=len(result["builds"]) + len(result.get("already_covered", {})),
                already_covered=len(result.get("already_covered", {})),
                preserved=result.get("preserved", 0),
                shared=result["suite"]["added"],
                modeled_us=result["suite_us"],
            )
        )
    if c == "strengthen":
        return strengthen(a.history, d, a.expect)
    if c == "history":
        record = inspect(a.history, deep=True, expected=a.expect)
        require(record, "missing history")
        return {k: record[k] for k in ("generation", "id", "suite", "targets")}
    if c == "check":
        require(not a.expect or a.history, "--expect requires --history")
        if a.history:
            record = inspect(a.history, expected=a.expect)
            require(record, "missing history")
            suite = record["suite"]
        else:
            suite = load_suite(a.suite) if a.suite else initial(d)
        return replay(d, suite, net)
    if c in ("propose", "promote"):
        prior = load_suite(a.prior) if a.prior else initial(d)
        if c == "propose":
            return fixed_from_capture(d, a.capture, prior)
        return publish_extension(d, prior, a.runs, a.destination)
    if c == "search":
        return Session(s, oracle(s, net, a.seed if a.noise else None)).run(a.policy, a.seed)
    if c == "arena":
        return communicate(Session(s, oracle(s, net, a.noise_seed)), sys.stdin, sys.stdout)
    if c == "rf":
        return evaluate_network(touchstone(a.file), read(a.contracts)[a.key])
    if c == "readback":
        marker, result = inspect_capture(a.capture)
        return {"source": marker["source"], "result": result}
    if c == "confirm":
        return confirm(a.runs)
    if hasattr(a, "plan"):
        plan = read(a.plan)
        _, tests = verify_plan(plan)
        if c == "plan":
            return dict(
                id=plan["id"],
                mode=plan["mode"],
                tests=[x.to_dict() for x in tests],
                instrument=plan["instrument"],
                **(
                    {"prior_id": plan["prior_id"], "max_calls": plan["max_calls"]}
                    if "prior_id" in plan
                    else {}
                ),
            )
        if c == "prepare":
            return dict(arm=arm_code(plan, read(a.profile)), network_access=False)
        if c == "capture":
            return capture(plan, read(a.profile), a.out, arm=a.arm)
        if c == "emulate":
            from .search import binding

            require(
                binding(s, ref) == plan["binding"]
                and canonical(d["spec"]) == canonical(plan["spec"]),
                "plan does not belong to case",
            )
            profile = demonstration_profile(plan, "control" if a.build == "reference" else "dut")
            profile["dut"] = "demo-" + a.build[:40]
            profile["fixture"] = "demo-" + digest(net)[:20]
            return {
                "source": "synthetic",
                # Give distinct plans separate repeatable noise streams. The
                # same initial readings must never be replayed across parts.
                "result": capture(
                    plan,
                    profile,
                    a.out,
                    fixture=Emulated(net, profile, seed=int(digest([net, plan["id"]])[:16], 16)),
                ),
            }
    raise ValueError("unhandled request")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        output = execute(args)
        if output is not None:
            print(canonical(output))
        if args.command == "check":
            return {"pass": 0, "fail": 1, "uncertain": 3}[output["verdict"]]
        if args.command == "rf":
            return {
                "pass_at_samples": 0,
                "application_miss": 1,
                "legacy_blocked": 1,
                "unresolved": 3,
            }[output["status"]]
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        ArithmeticError,
        RuntimeError,
        EOFError,
    ) as e:
        print(f"Nullbench stopped. {e}", file=sys.stderr)
        return 2
