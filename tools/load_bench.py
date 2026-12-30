"""Compile a disarmed paired acquisition. Reduce actual sample arrays offline.

There is deliberately no arbitrary transport argument and no live mode in
this module. Imported records are operator assertions, not authenticated
hardware evidence.
"""

from __future__ import annotations

import math
import re
from fractions import Fraction as Q

from nullbench import rp
from nullbench.emulator import Emulated, demonstration_profile
from nullbench.model import decimation, decode, digest, number, require, slug
from nullbench.plan import FS, PEAK_V, TARGET, N, configuration
from tools.load_cases import decimal, loaded
from tools.load_geometry import C, Load, lower, upper
from tools.load_plan import (
    MILLION,
    ROLES,
    STEPS,
    disk,
    exact_file,
    fields,
    integer,
    real,
    timing,
    validate,
    validate_evidence,
)
from tools.load_seek import seek

PHASES = ("before", "loaded", "after")
SOURCE = "waveform-emulation"
IMPORT = "unverified-local-import"


def compile_program(case, report, domain=None):
    """Prefer direct evidence. Forecasting is conditional on an extra model."""
    validate_evidence(case, report)
    action = report["action"]
    basis = "four-readings"
    evidence = digest(report)
    if not action and domain is not None:
        forecast = seek(case, domain)
        action = forecast["action"]
        basis = "conditional-resonance"
        evidence = digest(forecast)
    if not action:
        return None
    return _compile(case, action, basis, evidence)


def _compile(case, action, basis, evidence):
    spec = case.spec
    h = integer(action["hz"], 100, 100000)
    recipe = next(v for v in spec["recipes"] if v["id"] == action["recipe"])
    m = next(v for v in spec["menu"] if v["ohm"] == action["ohm"])
    times = timing(spec, h, recipe, m)
    require(times["cost_us"] == action["cost_us"], "wrong selection cost")
    d = decimation(h)
    settle = spec["timing"]["settle_cycles"]
    burst = settle + math.ceil(2 * N * d * h / FS) + math.ceil(0.25 * h)
    require(
        burst <= 50000 and burst / h <= 2 and spec["source_mvpp"] == round(2000 * PEAK_V),
        "outside review profile",
    )
    setting = dict(
        hz=h,
        records=recipe["records"],
        peak_v=PEAK_V,
        decimation=d,
        settle_s=settle / h,
        burst_cycles=burst,
        buffer_s=N * d / FS,
        samples=N,
    )
    route = [
        dict(role=role, phase=phase, ohm=m["ohm"] if phase == "loaded" else None)
        for role in ROLES
        for phase in PHASES
    ]
    request = dict(
        format="nullbench-load-program/1",
        target=TARGET,
        armed=False,
        transport="offline-only",
        basis=basis,
        case=case.identity(),
        spec=digest(spec),
        evidence=evidence,
        recipe=recipe,
        setting=setting,
        price=times,
        route=route,
        minimum_ppm=spec["minimum_ppm"],
        tolerance_ppm=spec["ppm"],
        off_before_each_change=True,
        offline_settings=configuration(setting),
    )
    return dict(**request, id=digest(request))


def program_check(program):
    body = {k: v for k, v in program.items() if k != "id"}
    require(
        program["format"] == "nullbench-load-program/1"
        and digest(body) == program["id"]
        and program["armed"] is False
        and program["transport"] == "offline-only"
        and program["offline_settings"] == configuration(program["setting"]),
        "program modified",
    )


def capture_index(program):
    """Local input template. Fill in measured resistance, calibration and run identifiers."""
    program_check(program)
    return dict(
        format="nullbench-load-index/1",
        program=program["id"],
        run="replace",
        lab="replace",
        calibration="replace",
        ratio_real=None,
        ratio_imag=None,
        radius=None,
        actual_ohm=None,
        frames=[
            dict(slot=i, **step, repeat=k, name=f"frame-{i}-{k:02}.json")
            for i, step in enumerate(program["route"])
            for k in range(program["setting"]["records"])
        ],
    )


def validate_index(program, index, source):
    require(source in (SOURCE, IMPORT), "unknown acquisition source")
    expected = capture_index(program)
    require(type(index) is dict and set(index) == set(expected), "incomplete capture metadata")
    for key in ("run", "lab", "calibration"):
        slug(index[key])
        require(index[key] != "replace", "complete local capture metadata")
    for key in ("run", "lab", "calibration", "ratio_real", "ratio_imag", "radius", "actual_ohm"):
        expected[key] = index[key]
    require(digest(index) == digest(expected), "wrong program, routing or acquisition order")
    radius = real(index["radius"])
    ratio = C(real(index["ratio_real"]), real(index["ratio_imag"]))
    require(Q(1, 4) <= ratio.sq() <= 4 and 0 < radius <= Q(1, 10), "invalid through calibration")
    load = Load(program["route"][1]["ohm"], program["tolerance_ppm"])
    resistance = index["actual_ohm"]
    require(
        type(resistance) is str
        and re.fullmatch(r"[1-9][0-9]{0,6}(?:\.[0-9]{1,12})?", resistance)
        and load.low <= Q(resistance) <= load.high,
        "load outside tolerance",
    )
    return dict(ratio_re=float(ratio.x), ratio_im=float(ratio.y))


def reduce(program, index, source, get):
    """Validate and reduce every waveform. The underlying files stay local."""
    profile = validate_index(program, index, source)
    results = []
    seen = set()
    for row in index["frames"]:
        a, b = get(row)
        require(
            type(a) is list and type(b) is list and len(a) == len(b) == N,
            "incomplete two-channel frame",
        )
        require(all(abs(number(v, -1, 1)) < 0.94 for v in (*a, *b)), "overrange or invalid sample")
        # Normalize signs of zero and equivalent numeric spellings before detecting repeats.
        token = digest([[float(v) if v else 0.0 for v in channel] for channel in (a, b)])
        require(token not in seen, "repeated frame")
        seen.add(token)
        z, stats = rp.reduce_record(a, b, program["setting"], profile)
        require(abs(stats["input_v"] - PEAK_V) <= 0.012, "unexpected reference amplitude")
        results.append(dict(frame=token, real=decimal(z.real), imag=decimal(z.imag)))
    return dict(index=index, source=source, values=results)


def import_run(program, folder):
    """Only the fixed frame names generated by capture_index are accepted."""
    index = decode(exact_file(folder, "index.json"))

    def get(row):
        frame = decode(exact_file(folder, row["name"]))
        fields(frame, "ch1 ch2")
        return frame["ch1"], frame["ch2"]

    return reduce(program, index, IMPORT, get)


def emulate(program, pair, seed=70, *, fault="", observer=None):
    """Drive only the built-in two-channel emulator, one isolated relay slot at a time."""
    integer(seed, 1, 1000000)
    idx = capture_index(program)
    idx.update(
        run=f"sim-{seed}",
        lab=f"model-{seed}",
        calibration=f"through-{seed}",
        ratio_real="1",
        ratio_imag="0",
        radius="0.00025",
        actual_ohm=str(program["route"][1]["ohm"]),
    )
    instruments = {}

    def get(row):
        role, i = row["role"], row["slot"]
        if i not in instruments:
            # A connection change never reuses a drive state. Verify all
            # earlier instruments are idle before a new emulator is created.
            for previous in instruments.values():
                rp.check_idle(rp.Recorder(previous), previous.profile)
            profile = demonstration_profile(program, role)
            e = Emulated(loaded(pair[role], row["ohm"]), profile, seed * 17 + i, fault)
            instruments[i] = e
        e = instruments[i]
        reader = rp.Recorder(e)
        rp.check_idle(reader, e.profile)
        result = rp.acquire(reader, program["setting"])
        rp.check_idle(reader, e.profile)
        if observer:
            observer(row, result)
        return result

    try:
        return reduce(program, idx, SOURCE, get)
    finally:
        for e in instruments.values():
            e.close()


def grade(program, run):
    """Accept a calibrated transfer only if its propagated error fits the purchased guard."""
    fields(run, "index source values")
    index, values = run["index"], run["values"]
    validate_index(program, index, run["source"])
    require(
        len(values) == len(index["frames"]) == len(set(v["frame"] for v in values)),
        "missing or duplicate records",
    )
    groups = {(r, p): [] for r in ROLES for p in PHASES}
    for row, item in zip(index["frames"], values, strict=True):
        fields(item, "frame real imag")
        groups[row["role"], row["phase"]].append(
            disk([item["real"], item["imag"], index["radius"]])
        )

    def center(rows):
        z = sum((d.value for d in rows), C(0)) / len(rows)
        return z, all(d.holds(z) for d in rows)

    u = real(index["radius"])
    g = Q(program["recipe"]["guard_ppm"], MILLION)
    threshold = Q(program["minimum_ppm"], MILLION)
    outcomes = {}
    for role in ROLES:
        o, steady = center(groups[role, "before"] + groups[role, "after"])
        m, repeat = center(groups[role, "loaded"])
        if not (steady and repeat):
            outcomes[role] = dict(status="drift-hold")
            continue
        v = lower(o.sq())
        if v <= u:
            outcomes[role] = dict(status="weak-open")
            continue
        t2 = m.sq() / o.sq()
        radius = u * (1 + upper(t2)) / (v - u)
        status = (
            "guard-hold"
            if radius > g
            else "pass"
            if t2 > (threshold + g) ** 2
            else "fail"
            if t2 < (threshold - g) ** 2
            else "uncertain"
        )
        outcomes[role] = dict(status=status, retention=float(lower(t2)), radius=float(radius))
    decisive = outcomes["control"]["status"] == "pass" and outcomes["dut"]["status"] == "fail"
    return dict(
        source=run["source"],
        program=program["id"],
        run=digest(run),
        external_confirmation=False,
        frames=len(values),
        results=outcomes,
        status="paired-rejection" if decisive else "hold",
    )


def empty_suite(spec):
    validate(spec)
    legacy = [
        dict(hz=h, state=k, minimum_ppm=spec["raw_min_ppm"], maximum_ppm=spec["raw_max_ppm"])
        for h in spec["hz"]
        for k in STEPS[:3]
    ]
    return dict(format="nullbench-load-suite/1", spec=digest(spec), legacy=legacy, added=[])


def assertion(program):
    return dict(
        hz=program["setting"]["hz"],
        ohm=program["route"][1]["ohm"],
        ppm=program["tolerance_ppm"],
        recipe=program["recipe"],
        minimum_ppm=program["minimum_ppm"],
    )


def history(spec, suite):
    """Verify an append-only chain back to every original acceptance point."""
    current = empty_suite(spec)
    seen = set()
    frames = set()

    def identifier(v):
        return isinstance(v, str) and re.fullmatch(r"[a-f0-9]{64}", v)

    for added in suite["added"]:
        fields(added, "parent test program runs source frames")
        test = added["test"]
        fields(test, "hz ohm ppm recipe minimum_ppm")
        require(
            added["parent"] == digest(current)
            and digest(test) not in seen
            and added["source"] in (IMPORT, SOURCE)
            and (not current["added"] or added["source"] == current["added"][0]["source"])
            and test["recipe"] in spec["recipes"]
            and test["ppm"] == spec["ppm"]
            and test["minimum_ppm"] == spec["minimum_ppm"]
            and test["ohm"] in {m["ohm"] for m in spec["menu"]}
            and type(test["hz"]) is int
            and 100 <= test["hz"] <= 100000
            and type(added["runs"]) is list
            and len(set(added["runs"])) == len(added["runs"]) == 2
            and type(added["frames"]) is list
            and frames.isdisjoint(added["frames"])
            and len(set(added["frames"])) == len(added["frames"]) == 12 * test["recipe"]["records"]
            and all(identifier(k) for k in [added["program"], *added["runs"], *added["frames"]]),
            "invalid regression history",
        )
        frames.update(added["frames"])
        seen.add(digest(test))
        current["added"].append(added)
    require(digest(current) == digest(suite), "lost or changed legacy assertion")
    return True


def extend(spec, prior, program, runs):
    history(spec, prior)
    program_check(program)
    require(
        program["spec"] == digest(spec) and len(runs) == 2,
        "expected two confirmations on the same contract",
    )
    first, second = runs
    require(
        first["source"] == second["source"]
        and all(first["index"][k] != second["index"][k] for k in ("run", "lab", "calibration")),
        "distinct runs, sites and calibrations required",
    )
    require(
        not {v["frame"] for v in first["values"]}.intersection(
            v["frame"] for v in second["values"]
        ),
        "reused waveform across confirmations",
    )
    grades = [grade(program, v) for v in runs]
    require(all(g["status"] == "paired-rejection" for g in grades), "confirmation inconclusive")
    entry = dict(
        test=assertion(program),
        parent=digest(prior),
        program=program["id"],
        source=first["source"],
        runs=[r["run"] for r in grades],
        frames=[v["frame"] for run in runs for v in run["values"]],
    )
    suite = {**prior, "added": [*prior["added"], entry]}
    history(spec, suite)
    return suite


def replay(case, suite, confirmations):
    """Recheck *every* original and added assertion with fresh graded data."""
    history(case.spec, suite)
    require(
        len(confirmations) == len(suite["added"]), "one paired acquisition per added test required"
    )
    results = {
        role: [row["decision"] for row in case.legacy() if row["role"] == role] for role in ROLES
    }
    seen = {s for entry in suite["added"] for s in entry["runs"]}
    frames = {s for entry in suite["added"] for s in entry["frames"]}
    for item, (program, run) in zip(suite["added"], confirmations, strict=True):
        require(
            item["program"] == program["id"]
            and assertion(program) == item["test"]
            and item["source"] == run["source"],
            "wrong regression measurement",
        )
        decision = grade(program, run)
        require(
            decision["run"] not in seen and frames.isdisjoint(v["frame"] for v in run["values"]),
            "regression replay requires fresh captures",
        )
        seen.add(decision["run"])
        frames.update(v["frame"] for v in run["values"])
        for role in ROLES:
            results[role].append(decision["results"][role]["status"])
    return {
        role: dict(
            checks=len(grades),
            outcome="fail"
            if "fail" in grades
            else "pass"
            if all(x == "pass" for x in grades)
            else "hold",
        )
        for role, grades in results.items()
    }
