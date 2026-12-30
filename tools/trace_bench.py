"""A bounded, measurement-driven Trace session for the passive two-channel fixture.

The default path is offline. Compilation, preparation, replay and emulation
never contact an instrument. An explicit capture binds a fresh approval to the
complete program, calibrated site profile and adaptive budget. A fixed
confirmation remains a separate operation in the original runner.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
from contextlib import closing
from pathlib import Path

from nullbench import rp
from nullbench.agent import BUDGET_US, Reading
from nullbench.emulator import Emulated, demonstration_profile
from nullbench.model import Tone, canonical, decode, digest, read, require
from nullbench.plan import acquisition, compile_search
from nullbench.storage import put_once
from tools.fixed_trace import plan, verify
from tools.next_probe import context
from tools.trace_audit import verify_points
from tools.trace_cases import demo, ridge
from tools.trace_io import json_bytes, load, recommended

FORMAT = "nullbench-adaptive-trace/1"
CONTROLLER = "inverse-fixed-12-12/1"


def design_input(path):
    """Accept an existing case even when the first measurement has yet to be made."""
    from nullbench.journal import initial
    from nullbench.netlist import parse
    from tools.next_probe import DEFAULT, VERSION
    from tools.trace_io import read_text

    path = Path(path)
    require(not path.is_symlink(), "use a regular design input")
    prior = None
    if path.is_dir() and not (path / "readings.csv").exists():
        ref = parse(read_text(path / "reference.cir"))
        spec = decode(read_text(path / "spec.json"))
        case = dict(format="nullbench/1", reference=ref, spec=spec, builds={"nominal": ref})
        if (path / "prior.json").exists():
            prior = decode(read_text(path / "prior.json"))
        options = (
            decode(read_text(path / "options.json")) if (path / "options.json").exists() else {}
        )
        require(
            type(options) is dict and set(options) <= {"mode", "source_hz", "domain"},
            "unknown options",
        )
        # Compare optional mask comments to the explicit specification.
        from tools.trace_io import as_csv, assemble

        fixed = prior if prior is not None else initial(case)
        dummy = [dict(**t, real=0, imag=0, radius=0.012) for t in fixed["legacy"] + fixed["added"]]
        return assemble(read_text(path / "reference.cir"), as_csv(dummy), spec, prior, **options)
    if not path.is_file():
        return load(path)
    obj = decode(read_text(path, 2_000_000))
    if obj.get("format") != "nullbench/1":
        return load(path)
    prior = initial(obj)
    rows = [dict(**t, real=0, imag=0, radius=0.012) for t in prior["legacy"]]
    return dict(
        format=VERSION,
        spec=obj["spec"],
        reference=obj["reference"],
        readings=rows,
        prior=prior,
        mode="either",
        domain=DEFAULT,
        source_hz=0,
    )


def compile_program(data, cap=4, budget_us=BUDGET_US):
    """Strip every input observation. A run must use only its own measurements."""
    s, ref, installed, *_ = context(data)
    require(type(budget_us) is int and 1 <= budget_us <= BUDGET_US, "invalid additional cost cap")
    require(len(installed) + cap <= 80, "too many observations for Trace")
    require(
        len(ref) <= 15 and len({n for _, a, b, _ in ref for n in (a, b)}) <= 10,
        "reference too large for diagnosis",
    )
    case = dict(format="nullbench/1", spec=data["spec"], reference=ref, builds={"nominal": ref})
    fixed = compile_search(case, data["prior"], max_calls=cap)
    # The native recorder checks the number of frames, instrument limits,
    # reference and installed suite. The online menu stays in these bands.
    rp.validate(fixed, demonstration_profile(fixed), False)
    for band in s.bands:
        for recipe in s.recipes:
            for h in (band.lo, band.hi):
                acquisition(s, Tone(h, recipe.name))
    body = dict(
        format=FORMAT,
        controller=CONTROLLER,
        search=fixed,
        budget_us=budget_us,
        input={k: v for k, v in data.items() if k != "readings"},
    )
    return decode(canonical({**body, "id": digest(body)}))


def program_check(program):
    parent = program["input"]
    prior = parent["prior"]
    empty = [dict(**t, real=0, imag=0, radius=0.012) for t in prior["legacy"] + prior["added"]]
    rebuilt = compile_program(
        {**parent, "readings": empty}, program["search"]["max_calls"], program["budget_us"]
    )
    require(digest(rebuilt) == digest(program), "adaptive program or bounds changed")
    return program["search"]


def approved(program, profile, *, live, today=None):
    plan = program_check(program)
    spec, tests = rp.validate(plan, profile, live, today)
    require(profile["role"] == "dut" or not live, "use a fixed comparison for a physical control")
    return spec, tests


def authorization(program, profile):
    approved(program, profile, live=True)
    return "TRACE-ARM-" + digest([program, profile])[:20]


def protocol(program, profile, transport, *, live=False, today=None):
    """Run the controller on measured ratios. A test double supplies samples, never verdicts."""
    s, installed = approved(program, profile, live=live, today=today)
    io = rp.Recorder(transport)
    rp.check_idle(io, profile)
    quiet = rp.acquire(io, acquisition(s, installed[0]), quiet=True)
    require(max(max(map(abs, channel)) for channel in quiet) < 0.02, "fixture is already driven")
    readings = []
    history = set()
    features = []
    frames = 0
    spent = 0
    planned = []
    decisions = []
    cap = program["search"]["max_calls"]

    def measure(t):
        nonlocal frames
        settings = acquisition(s, t)
        require(frames + settings["records"] <= rp.MAX_RECORDS, "recorder budget exceeded")
        values = []
        checks = []
        for _ in range(settings["records"]):
            a, b = rp.acquire(io, settings)
            key = digest([a, b])
            require(key not in history, "repeated buffer")
            history.add(key)
            frames += 1
            ratio, fit = rp.reduce_record(a, b, settings, profile)
            values.append(ratio)
            checks.append({**fit, "waveform_id": key})
        center = sum(values) / len(values)
        spread = max(abs(z - center) for z in values)
        require(spread < 0.02, "inconsistent replicates")
        guard = max(
            settings["guard"], profile["systematic"] + spread + max(q["drift"] for q in checks)
        )
        require(guard <= 0.075, "measurement uncertainty too large")
        item = Reading(t, center.real, center.imag, guard)
        readings.append(dict(**t.to_dict(), real=item.real, imag=item.imag, radius=guard))
        features.append(dict(**item.message(s), fits=checks))
        return item.verdict(s)

    def evidence():
        return {**program["input"], "readings": readings}

    for t in installed:
        measure(t)
    outcome = "budget"
    if any(v["verdict"] != "pass" for v in features):
        outcome = "installed_blocked"
    else:
        for i in range(cap):
            if not planned:
                # All outputs must be idle while the controller is thinking.
                rp.check_idle(io, profile)
                current = evidence()
                q = plan(current, limit=12, rounds=12)
                verify(current, q)
                verify_points(current, q)
                require(q["grades"] == [x["verdict"] for x in features], "guard disagreement")
                planned = recommended(q)
                decisions.append(
                    dict(
                        after=i,
                        input_id=digest(current),
                        proof_id=digest(q),
                        role=q["role"],
                        settings=[t.to_dict() for t in planned],
                    )
                )
                if not planned:
                    outcome = q["status"]
                    break
            tone = planned.pop(0)
            require(tone not in {Tone(q["hz"], q["recipe"]) for q in readings}, "duplicate probe")
            cost = s.cost(tone)
            if spent + cost > program["budget_us"]:
                break
            spent += cost
            rp.check_idle(io, profile)
            outcome_now = measure(tone)
            if outcome_now == "fail":
                outcome = "witness"
                break
            if readings[-1]["radius"] > s.recipe(tone.recipe).guard:
                planned.clear()
    rp.check_idle(io, profile)
    trace = evidence()
    grades = [v[-1] for v in context(trace)[3]]
    require(grades == [q["verdict"] for q in features], "inconsistent grades")
    return dict(
        outcome=outcome,
        trace=trace,
        records=features,
        frames=frames,
        decisions=decisions,
        installed_us=sum(s.cost(t) for t in installed),
        additional_us=spent,
        calls=len(readings) - len(installed),
        field_confirmed=False,
    ), io.events


def inspect(path):
    path = Path(path)
    require(not path.is_symlink() and path.is_dir(), "expected a run directory")
    for key in ("intent.json", "result.json", "traffic.json.gz"):
        file = path / key
        require(
            file.is_file() and not file.is_symlink(),
            "incomplete capture. Check the bench and use a new run ID",
        )
    marker = read(path / "intent.json")
    result = read(path / "result.json")
    require(
        marker["source"] in ("instrument", "synthetic") and result["intent"] == digest(marker),
        "invalid run intent",
    )
    with gzip.open(path / "traffic.json.gz", "rb") as f:
        blob = f.read(130_000_001)
    require(len(blob) < 130_000_001, "oversized traffic")
    events = decode(blob)
    require(digest(events) == result["events_id"], "waveform traffic changed")
    io = rp.Replay(events)
    derived, _ = protocol(
        marker["program"],
        marker["profile"],
        io,
        live=marker["source"] == "instrument",
        today=dt.date.fromisoformat(marker["day"]),
    )
    require(next(io.events, None) is None, "unconsumed command traffic")
    require(
        digest(derived) == digest(result["derived"]), "replayed measurements or decisions differ"
    )
    return marker, result


def capture(program, profile, path, *, fixture=None, arm=None):
    """Never retry a partial operation. An existing complete run is verified read-only."""
    path = Path(path)
    live = fixture is None
    source = "instrument" if live else "synthetic"
    require(not path.is_symlink(), "invalid run path")
    if path.exists():
        marker, result = inspect(path)
        require(
            marker["source"] == source
            and digest(marker["program"]) == digest(program)
            and digest(marker["profile"]) == digest(profile),
            "different run already present",
        )
        return result
    approved(program, profile, live=live)
    if live:
        require(
            arm == authorization(program, profile),
            "explicit approval for this adaptive run is required",
        )
    else:
        require(arm is None, "emulation never uses live approval")
    marker = dict(
        program=program,
        profile=profile,
        source=source,
        day=dt.datetime.now(dt.timezone.utc).date().isoformat(),
    )
    path.mkdir(parents=True, exist_ok=False)
    put_once(path / "intent.json", json_bytes(marker))
    require(digest(read(path / "intent.json")) == digest(marker), "intent readback failed")
    with closing(rp.TCP(profile) if live else fixture) as transport:
        actual, events = protocol(program, profile, transport, live=live)
    payload = canonical(events).encode("ascii")
    require(len(payload) <= 130_000_000, "recording too large")
    result = dict(intent=digest(marker), events_id=digest(events), derived=actual)
    put_once(path / "traffic.json.gz", gzip.compress(payload, compresslevel=3, mtime=0))
    put_once(path / "result.json", json_bytes(result))
    return inspect(path)[1]


def summarize(source, run):
    result = run["derived"]
    return dict(
        source=source,
        field_confirmed=False,
        trace=digest(result["trace"]),
        records=result["frames"],
        outcome=result["outcome"],
        calls=result["calls"],
        installed_us=result["installed_us"],
        additional_us=result["additional_us"],
        steps=result["decisions"],
        grades=[v["verdict"] for v in result["records"]],
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    draft = commands.add_parser("compile", help="strip input readings and seal a disarmed search")
    draft.add_argument("trace", type=Path)
    draft.add_argument("output", type=Path)
    draft.add_argument("--calls", type=int, default=4)
    draft.add_argument("--budget-us", type=int, default=BUDGET_US)
    em = commands.add_parser(
        "emulate", help="exercise the complete sampled loop without a connection"
    )
    em.add_argument("run", type=Path)
    em.add_argument("--control", action="store_true")
    check = commands.add_parser("check", help="reprocess every saved frame offline")
    check.add_argument("run", type=Path)
    for name in ("prepare", "capture"):
        cmd = commands.add_parser(name)
        cmd.add_argument("program", type=Path)
        cmd.add_argument("profile", type=Path)
        if name == "capture":
            cmd.add_argument("run", type=Path)
            cmd.add_argument("--arm", required=True)
    for cmd in (em, check, commands.choices["capture"]):
        cmd.add_argument("--report", type=Path, help="new disarmed Trace result directory")
    a = p.parse_args(argv)
    try:
        if a.action == "compile":
            program = compile_program(design_input(a.trace), a.calls, a.budget_us)
            put_once(a.output, json_bytes(program))
            print(
                canonical(
                    dict(
                        program=program["id"],
                        profile_plan=program["search"]["id"],
                        extra_calls=a.calls,
                        budget_us=a.budget_us,
                    )
                )
            )
            return
        if a.action == "check":
            marker, result = inspect(a.run)
            source = marker["source"]
        elif a.action == "emulate":
            program = compile_program(demo(), cap=6)
            parent, net = ridge()
            profile = demonstration_profile(
                program["search"], role="control" if a.control else "dut"
            )
            main_net = parent["reference"] if a.control else net
            fixture = Emulated(main_net, profile, seed=489 if a.control else 485)
            result = capture(program, profile, a.run, fixture=fixture)
            source = "synthetic"
        else:
            program, profile = read(a.program), read(a.profile)
            if a.action == "prepare":
                print(
                    canonical(
                        dict(
                            program=program["id"],
                            extra_calls=program["search"]["max_calls"],
                            budget_us=program["budget_us"],
                            approval=authorization(program, profile),
                        )
                    )
                )
                return
            result = capture(program, profile, a.run, arm=a.arm)
            source = "instrument"
        if a.report:
            from tools.locate import solve_to

            solve_to(result["derived"]["trace"], a.report)
        print(canonical(summarize(source, result)))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
        EOFError,
    ) as error:
        p.error(str(error))


if __name__ == "__main__":
    main()
