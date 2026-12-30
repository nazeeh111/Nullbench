"""Choose and verify a measurement from a passive reference and complex readings.

Run without arguments for an offline demonstration. Use --example DIR to
write two editable inputs. Run on DIR to produce a checked, disarmed handoff.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

from nullbench.model import canonical, decode, digest, require
from tools.fixed_trace import verify
from tools.next_probe import context
from tools.trace_delivery import check_batch_files, export, render_members, solve
from tools.trace_io import (
    append,
    from_capture,
    load,
    parse_csv,
    read_text,
    template,
    write_files,
)
from tools.trace_lab import view


def check(root, *, external=None):
    """Rebuild the decision from the declared observations and compare every member."""
    require(root.is_dir() and not root.is_symlink(), "expected a result directory")
    receipt = decode(read_text(root / "receipt.json", 100000))
    require(
        receipt["format"] == "nullbench-trace-package/1"
        and isinstance(receipt["files"], dict)
        and set(receipt["files"]) == {p.name for p in root.iterdir()} - {"receipt.json"},
        "unexpected or missing member",
    )
    for file in root.iterdir():
        if file.name == "receipt.json":
            continue
        require(
            file.is_file()
            and not file.is_symlink()
            and file.stat().st_size <= 32_000_000
            and hashlib.sha256(file.read_bytes()).hexdigest() == receipt["files"][file.name],
            "changed or oversized file " + file.name,
        )
    data = load(root / "trace.json")
    require(digest(data) == receipt["input_id"], "wrong input")
    proof = decode(read_text(root / "proof.json", 32_000_000))
    verify(data, proof)
    files = solve(data, proof["search_limit"], proof["round_limit"])
    require(digest(proof) == digest(files["proof.json"]), "the search does not reproduce")
    contents = render_members(files, view(files))
    require(
        set(contents) == {f.name for f in root.iterdir()}
        and all((root / name).read_bytes() == raw for name, raw in contents.items()),
        "handoff differs from regenerated evidence",
    )
    check_batch_files(root, files)
    if external:
        from tools.trace_audit import check as independent

        checks = independent(data, proof, external)
        if "repeat.json" in files:
            r = files["repeat.json"]
            combined = r["single"]["cuts"] + (r["portfolio"] or {}).get("cuts", [])
            checks["repeat"] = independent(
                data,
                dict(cuts=combined, fixed=dict(tests=r["tests"]), action=proof["action"]),
                external,
            )
        print(canonical(checks), file=sys.stderr)
    return files


def solve_to(data, out=None, limit=18, rounds=24):
    context(data)
    files = solve(data, limit, rounds)
    if out is None:
        name = digest([data, limit, rounds])[:16]
        out = Path("build/trace") / name
    export(out, files, view(files))
    return out, files


def describe(root, files, machine=False):
    d = files["dispatch.json"]
    p = files["proof.json"]
    status = p["status"]
    fixed = p.get("fixed", {})
    if machine:
        print(
            canonical(dict(result=d, location=str(root), status=status, proof=fixed.get("status")))
        )
        return
    print(f"{p['installed']} installed checks · {p['readings']} measured · {p['input_id'][:12]}")
    if d["commands"]:
        if d["purpose"] == "confirmation":
            print("An added reading failed. Repeat the installed suite and one failing check.")
        elif d["purpose"] == "exploration":
            print("Exploratory measurement. A fixed rejection is still unproved.")
        elif fixed["status"] == "optimal":
            print("Minimum added cost proved for a fixed set under the stated model.")
        else:
            print(f"A fixed set works. The lower bound is {fixed['lower_us'] / 1000:.3f} ms.")
        print(
            " + ".join(f"{c['hz']:,} Hz ({c['recipe']})" for c in d["commands"])
            + f" · {d['price_us'] / 1000:.3f} ms added"
        )
        if d["batch_us"] is not None:
            print(
                f"Full replay {d['batch_us'] / 1000:.3f} ms · {d['records']} records · {len(d['plan_ids'])} disarmed plan(s)"
            )
        else:
            print("Hardware export unavailable. " + str(d["hardware_limit"]))
    else:
        print(
            {
                "inconsistent": "No supported model fits. Check the observations and calibration.",
                "installed_blocked": "The original measurements did not all pass.",
                "control_blocked": "The control does not pass at the failed setting.",
                "reference_possible": "The reference still fits. No decisive new setting found.",
                "no_control": "No additional setting meets the control requirement.",
            }.get(status, "No verified decision. The search remains open.")
        )
    if "repeat" in d:
        r = d["repeat"]
        if r["original_may_escape"]:
            print("The observed setting can miss on repeat under the stated error bounds.")
        if r["tests"]:
            print(
                "Robust repeat · "
                + " + ".join(f"{c['hz']:,} Hz ({c['recipe']})" for c in r["tests"])
                + f" · {r['cost_us'] / 1000:.3f} ms added"
            )
            if r["hardware_limit"]:
                print("No repeat hardware export. " + r["hardware_limit"])
            else:
                print(
                    "Use repeat-batches.json for this alternative and recheck every installed setting."
                )
        else:
            print("Repeatability remains unproved. Do not promote the original reading.")
    for q in d["check_again"]:
        print(f"Check row {q['index'] + 1} again at {q['hz']} Hz. The other rows admit a fit.")
    for group in d["aliases"]:
        print("Identical transfer at these placements for equal parts · " + ", ".join(group))
    print((root / "Trace.html").resolve())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", nargs="?", type=Path, help="input folder or trace.json")
    actions = p.add_mutually_exclusive_group()
    actions.add_argument(
        "--example", type=Path, metavar="DIR", help="write a passive deck and readings.csv"
    )
    actions.add_argument(
        "--check", type=Path, metavar="DIR", help="verify proof and regenerate every result"
    )
    actions.add_argument(
        "--append", type=Path, metavar="CSV", help="add new readings to a checked result folder"
    )
    actions.add_argument(
        "--capture",
        type=Path,
        metavar="DIR",
        help="replay a completed single-plan capture against a checked result",
    )
    actions.add_argument(
        "--serve", action="store_true", help="open a local-only solver on a spare loopback port"
    )
    p.add_argument("--out", type=Path, help="empty output directory")
    p.add_argument("--limit", type=int, default=18, help="single-probe iterations (1 to 64)")
    p.add_argument("--rounds", type=int, default=24, help="fixed-set refinements (0 to 96)")
    p.add_argument(
        "--ngspice", type=Path, metavar="PATH", help="also replay AC voltages during --check"
    )
    p.add_argument("--json", action="store_true", help="machine-readable decision")
    a = p.parse_args(argv)
    try:
        require(not a.ngspice or a.check, "use --ngspice with --check")
        if a.example or a.check or a.serve:
            require(
                not a.input and not a.out and a.limit == 18 and a.rounds == 24,
                "unexpected solve options",
            )
            if a.serve:
                from tools.trace_host import serve

                serve()
            elif a.example:
                contents = template()
                write_files(a.example, {k: s.encode() for k, s in contents.items()})
                load(a.example)
                print(a.example.resolve())
            else:
                files = check(a.check, external=a.ngspice)
                describe(a.check, files, a.json)
                if not a.json:
                    print("Verified all files, decisions and schedules.")
            return
        if a.append or a.capture:
            require(a.input, "select a checked results directory")
            files = check(a.input)
            old, proof = files["trace.json"], files["proof.json"]
            if a.append:
                data = append(old, proof, parse_csv(read_text(a.append)))
            else:
                mark = decode(read_text(a.capture / "intent.json", 1_000_000))
                stronger = files["dispatch.json"].get("repeat", {})
                group = "trace"
                if mark["plan"]["id"] in stronger.get("plan_ids", []):
                    group = "repeat"
                    proof = {**proof, "fixed": dict(tests=stronger["tests"])}
                plans = [
                    files[k]
                    for k in files
                    if k.startswith(group + "-part") and k.endswith(".plan.json")
                ]
                data, source = from_capture(old, proof, plans, [a.capture])
                print(f"Replayed a {source} capture. No field promotion.", file=sys.stderr)
        elif a.input:
            data = load(a.input)
        else:
            require(
                not a.json and a.limit == 18 and a.rounds == 24,
                "supply an input to use solve options",
            )
            out = a.out or Path("build/trace-demo")
            html = view()
            write_files(out, {"Trace.html": html.encode()})
            print((out / "Trace.html").resolve())
            return
        dest, files = solve_to(data, a.out, a.limit, a.rounds)
        describe(dest, files, a.json)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        ArithmeticError,
        csv.Error,
        RecursionError,
    ) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
