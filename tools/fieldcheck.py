"""Fieldcheck. Replay failures offline or qualify local two-tone exports."""

from __future__ import annotations

import argparse
import csv
import sys
import zipfile
from pathlib import Path
from zipimport import zipimporter

from nullbench.model import canonical, decode, digest, read, require
from nullbench.storage import put_once
from tools import field_charge, field_gate, field_link, field_response, field_schedule
from tools import field_monitor as bench
from tools.field_source import ROOT, encode, publish, sha


def model():
    if isinstance(__loader__, zipimporter):
        return decode(__loader__.get_data("example/two-tone.json"))["rule"]
    return read(ROOT / "pair/pilot.json")["plans"]["fast"]


def lab_files():
    if isinstance(__loader__, zipimporter):
        with zipfile.ZipFile(__loader__.archive) as z:
            return {n[8:]: z.read(n) for n in z.namelist() if n.startswith("example/")}
    from tools.field_lab import recipes, render

    return {
        "Fieldcheck.html": render(),
        "two-tone.json": encode(bench.request(model())),
        "experiments.json": encode(recipes()),
        **bench.example(),
    }


def export(folder, check):
    folder = bench.path_guard(folder)
    items = lab_files()
    for key, raw in items.items():
        require(Path(key).name == key, "nested archive member")
        path = folder / key
        if check or path.exists() or path.is_symlink():
            require(
                path.is_file() and not path.is_symlink() and path.read_bytes() == raw,
                "use a fresh output folder or verify the installed version",
            )
    for key, raw in items.items():
        if not check:
            put_once(folder / key, raw)
    return {k: sha(b) for k, b in items.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    tasks = parser.add_subparsers(dest="action")
    lab = tasks.add_parser(
        "lab", help="build the offline lab, test settings and three synthetic CSV examples"
    )
    lab.add_argument("folder", type=Path, nargs="?", default=Path("build/fieldcheck"))
    lab.add_argument("--check", action="store_true")
    for name, help_text in (
        ("predict", "save the first two-tone alarm before reading capacities"),
        ("confirm", "supply five reference and three later discharges"),
        ("retest", "apply the locked regression to three fresh discharges"),
    ):
        cmd = tasks.add_parser(name, help=help_text)
        cmd.add_argument("csv", type=Path)
        cmd.add_argument("folder", type=Path, help="local evidence directory for this unit")
        cmd.add_argument("--check", action="store_true", help="recompute without writing")
    history = tasks.add_parser("history", help="verify the chain and display outcomes")
    history.add_argument("folder", type=Path)
    selected = tasks.add_parser(
        "charge", help="price a guarded discharge test or apply a frozen current mask"
    )
    selected.add_argument("csv", type=Path)
    selected.add_argument("--nominal-a", type=int, choices=(1, 2, 4))
    selected.add_argument("--limit-mah", type=int)
    selected.add_argument("--reuse", type=Path, help="apply one previously saved mask unchanged")
    selected.add_argument(
        "--idle-record",
        type=Path,
        help="capture-bound independent idle attestation for an interlocked mask",
    )
    selected.add_argument("--out", type=Path)
    selected.add_argument(
        "--check", action="store_true", help="compare with an existing --out receipt"
    )
    plan = tasks.add_parser(
        "schedule", help="compile and independently verify a byte acquisition schedule"
    )
    plan.add_argument("minimum", type=int)
    plan.add_argument("maximum", type=int)
    motion = tasks.add_parser("motion", help="separate command response from common trigger drift")
    motion.add_argument("csv", type=Path)
    motion.add_argument(
        "--lane",
        type=int,
        choices=(8, 10, 12, 14),
        required=True,
        help="lower numbered member of the addressed pair",
    )
    motion.add_argument(
        "--answers", type=Path, help="ordered JSON list of requested follow-up answers"
    )
    assumptions = motion.add_mutually_exclusive_group()
    assumptions.add_argument(
        "--periodic", action="store_true", help="require exact repetition for later reads"
    )
    assumptions.add_argument(
        "--clock", type=int, help="independently qualified trigger radius about zero, in samples"
    )
    motion.add_argument("--out", type=Path)
    motion.add_argument("--check", action="store_true")
    gate = tasks.add_parser("gate", help="check eight simultaneous returns in four byte positions")
    gate.add_argument("csv", type=Path)
    gate.add_argument(
        "--compare", type=Path, help="separate capture under the same qualified conditions"
    )
    gate.add_argument("--out", type=Path, help="store a write-once result")
    gate.add_argument(
        "--check", action="store_true", help="require the saved outcome without writing"
    )
    link = tasks.add_parser(
        "link", help="design a four-setting regression for an 8-to-12 bit analog loop"
    )
    link.add_argument("stage", choices=("fit", "verify", "screen"))
    link.add_argument("folder", type=Path)
    link.add_argument("calibration", type=Path)
    link.add_argument("evaluation", type=Path, nargs="?")
    link.add_argument("screen", type=Path, nargs="?")
    link.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action in (None, "lab"):
            folder = getattr(args, "folder", Path("build/fieldcheck"))
            results = export(folder, getattr(args, "check", False))
            print("Offline lab", folder / "Fieldcheck.html", results["Fieldcheck.html"])
            print("The three CSV examples are synthetic. Acquisition is disarmed.")
        elif args.action == "schedule":
            plan = field_schedule.solve(args.minimum, args.maximum)
            field_schedule.verify(plan)
            print(canonical(plan))
        elif args.action == "motion":
            require(not args.check or args.out, "--check requires --out")
            answers = decode(bench.read_file(args.answers)) if args.answers else []
            require(type(answers) is list, "expected ordered follow-up list")
            data = field_response.evaluate(
                bench.read_file(args.csv), args.lane, answers, args.periodic, args.clock
            )
            if args.out:
                publish(bench.path_guard(args.out), data, args.check)
            print(canonical(data))
        elif args.action == "gate":
            require(not args.check or args.out, "--check requires --out")
            before = bench.read_file(args.csv)
            data = (
                field_gate.compare(before, bench.read_file(args.compare))
                if args.compare
                else field_gate.evaluate(before)
            )
            if args.out:
                publish(bench.path_guard(args.out), data, args.check)
            print(canonical(data))
        elif args.action == "link":
            result = field_link.execute(
                args.stage, args.folder, args.calibration, args.evaluation, args.screen, args.check
            )
            print(
                canonical(dict(**field_link.summarize(result), armed=False, receipt=digest(result)))
            )
        elif args.action == "charge":
            require(not args.check or args.out, "--check requires --out")
            previous = decode(bench.read_file(args.reuse)) if args.reuse else None
            if args.reuse:
                require(type(previous) is dict, "expected a saved test plan")
            priced = field_charge.evaluate(
                bench.read_file(args.csv),
                limit=args.limit_mah,
                amperes=args.nominal_a,
                frozen=previous,
                idle_record=decode(bench.read_file(args.idle_record)) if args.idle_record else None,
            )
            if args.out:
                publish(bench.path_guard(args.out), priced, args.check)
            print(canonical(priced))
        elif args.action == "history":
            records, _ = bench.log(args.folder, model())
            print(
                canonical(
                    dict(
                        entries=[p.get("verdict", p.get("state")) for p in records],
                        latest=digest(records[-1]),
                        armed=False,
                    )
                )
            )
        else:
            item = bench.submit(
                args.action, args.folder, bench.read_file(args.csv), model(), args.check
            )
            if args.action == "predict":
                info = dict(
                    status=item["state"],
                    alarm=item["signal"]["at"],
                    reference=item["reference"],
                    follow=item["follow"],
                )
            else:
                info = dict(
                    status=item["verdict"],
                    regression=item["regression"] is not None,
                    visits=item["visits"],
                )
            print(canonical(dict(**info, armed=False, receipt=digest(item))))
    except (
        ValueError,
        OSError,
        csv.Error,
        KeyError,
        IndexError,
        TypeError,
        OverflowError,
        ArithmeticError,
    ) as exc:
        print("Hold for review.", str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
