"""Derived material for the offline interactive instrument and checked research record."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from zipimport import zipimporter

from nullbench.model import digest, read, require
from nullbench.storage import put_once
from tools.load_bench import (
    empty_suite,
    emulate,
    extend,
    grade,
    import_run,
    replay,
)
from tools.load_cases import demo, fixture, hidden, retention, sample, series
from tools.load_drift import cover, independent_price, programs
from tools.load_geometry import impedance, predict
from tools.load_plan import ROLES, Line, parse
from tools.load_scout import suggest
from tools.load_seek import seek
from tools.load_session import session

ROOT = Path("output/loadline")


def asset(name):
    if isinstance(__loader__, zipimporter):
        return __loader__.get_data(name).decode("utf-8")
    return (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8")


def pretty(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def example(name):
    """Return a synthetic measurement pack and its separate, evaluator-only netlists."""
    if name in ("divider", "unstable"):
        spec, raw, pair = demo()
        if name == "unstable":
            raw = sample(
                spec,
                pair,
                fixture,
                perturb=lambda h, k, s, r, u: (r, 0.004j if s == "check" and k == "dut" else 0j),
            )
        return spec, raw, pair, None, None
    s, raw, pair, d = hidden()
    if name == "resonance":
        return s, raw, pair, d, None
    require(name == "double", "unknown example")
    w = math.tau * 23254
    pair = {
        **pair,
        "dut": series(pair["dut"], [("R", 580), ("L", 580 / (w * 15)), ("C", 15 / (w * 580))]),
    }
    s = {**s, "unit": "double", "menu": s["menu"][1:]}
    raw = sample(s, pair, fixture, radius=1e-6)
    next_h = suggest(parse(s, raw), d)["hz"]
    supplement = sample({**s, "hz": [next_h]}, pair, fixture, radius=1e-6)
    return s, raw, pair, d, supplement


def schedule(case, domain, ppm=40000):
    result = cover(case, domain, ppm)
    runs = programs(case, domain, result) if result["status"] == "complete" else []
    return dict(certificate=result, programs=runs)


def witness(case, interval, role):
    """Materialize a concrete boundary circuit, including nuisance parameters and check load."""
    endpoint = interval[role]
    if endpoint["status"] != "full" or "outside" not in endpoint:
        return None
    outside = endpoint["outside"]
    recipe = next(v for v in case.spec["recipes"] if v["id"] == interval["recipe"])
    line = Line(case, interval["hz"], recipe)
    proof = outside["proof"]
    omit = proof["omit"]
    b = line.boundary(role, outside["ohm"], omit)
    require(b.check(proof) == "blocked", "missing price witness")
    m = b.witness(proof)
    z = impedance(b.a, b.b, m)
    gain = (m[0] - m[1]) * (b.a + z) / z
    offset = m[0] - gain
    load, reading = line.omitted(role, omit)
    # Minimize the residual quadratic over the omitted resistor tolerance.
    e = m[0] - reading.value
    f = (offset - reading.value) * z
    alpha = e.sq() - reading.radius**2
    beta = (e * f.conj()).x - reading.radius**2 * z.x
    choices = [load.low, load.high]
    if alpha > 0 and load.low < -beta / alpha < load.high:
        choices.append(-beta / alpha)
    c = next(t for t in choices if reading.holds(predict(b.a, m, z, t)))
    y = predict(b.a, m, z, c)
    fitted = (*m, y)
    disks = (*b.triple.readings, reading)
    errors = [math.sqrt(float((p - d.value).sq() / d.radius**2)) for p, d in zip(fitted, disks)]
    require(all(x <= 1 + 1e-12 for x in errors), "witness outside a raw measurement")
    return dict(
        role=role,
        ohm=outside["ohm"],
        actual_ohm=float(b.r),
        limit=float(b.target),
        z_ohm=z.pair(),
        gain=gain.pair(),
        offset=offset.pair(),
        omitted=omit,
        pilot_ohm=[float(k) for k in (b.a, b.b, c)],
        relative_error=errors,
        retention=abs(float(b.r) / (float(b.r) + complex(z))),
        kind=proof["by"],
    )


def drift_examples():
    """The demo has ideal Zc=180 and a single shifted impedance peak."""
    s, raw, pair, domain, _ = example("resonance")
    case = parse(s, raw)
    f = seek(case, domain)
    single = cover(case, domain, 0)
    double = cover(case, domain, 40000)
    offers = {(x["ohm"], x["recipe"]): x["band"] for x in f["offers"]}

    def enrich(result):
        tests = []
        for row in result["tests"]:
            a, b = offers[row["ohm"], row["recipe"]]
            low, high = (row["hz"] + 0.05) / b, (row["hz"] - 0.05) / a
            tests.append({**row, "left": low, "right": high, "certified": [a, b]})
        return dict(cost_us=result["cost_us"], tests=tests)

    r = pair["dut"][-3][-1]
    l = pair["dut"][-2][-1]
    c = pair["dut"][-1][-1]
    frequency = 1 / (math.tau * math.sqrt(l * c))
    cap = s["ppm"] / 1e6
    limit = s["minimum_ppm"] / 1e6

    def sweep(tests):
        best = []
        for k in range(-400, 401):
            drift = 1 + k / 10000
            score = 1
            for t in tests:
                # For a constant control impedance with one parallel RLC,
                # ratio is worst at the end farthest in log frequency.
                adverse = max(
                    retention(pair["dut"], (t["hz"] + df) / drift, t["ohm"] * (1 + cap))
                    for df in (-0.05, 0.05)
                )
                score = min(score, adverse)
                require(
                    retention(pair["control"], t["hz"], t["ohm"] * (1 - cap)) > limit + 0.024,
                    "control failure",
                )
            best.append(score)
        return dict(
            tested=len(best),
            worst=max(best),
            protected=sum(t < limit - 0.024 for t in best),
            within_spec=sum(t >= limit for t in best),
        )

    return dict(
        peak=frequency,
        R=r,
        L=l,
        C=c,
        Zc=180,
        spec=s,
        direct=enrich(single),
        drift=enrich(double),
        total=f["settings"],
        certified=f["certified"],
        measured={
            str(h): round(retention(pair["dut"], h, s["low_ohm"] * (1 - cap)), 12) for h in s["hz"]
        },
        sweep=dict(direct=sweep(single["tests"]), drift=sweep(double["tests"])),
    )


def corroborate(case, program, pair=None, folders=None, prior=None):
    require(
        program is not None and (pair is None) != (folders is None),
        "choose simulation or local records",
    )
    if folders:
        require(len(folders) == 2, "two independent records required")
        runs = [import_run(program, f) for f in folders]
    else:
        runs = [emulate(program, pair, i) for i in (21, 48)]
    previous = prior if prior is not None else empty_suite(case.spec)
    grades = [grade(program, v) for v in runs]
    result = dict(
        format="nullbench-load-corroboration/1",
        physical_confirmation=False,
        grades=grades,
        original=digest(previous),
        promoted=None,
    )
    if all(v["status"] == "paired-rejection" for v in grades):
        suite = extend(case.spec, previous, program, runs)
        result.update(promoted=digest(suite))
        return result, suite, runs
    return result, None, runs


def rehearsal(name, *, capture=None):
    spec, raw, pair, domain, extra = example(name)
    case = parse(spec, raw)
    step = session(case, domain, extra)
    program = step["program"]
    record, suite, runs = corroborate(case, program, pair)
    require(suite is not None, "example failed on the emulator")
    fresh = emulate(program, pair, 111, observer=capture)
    outcome = replay(case, suite, [(program, fresh)])
    require(
        outcome["control"]["outcome"] == "pass" and outcome["dut"]["outcome"] == "fail",
        "regression replay disagrees",
    )
    # No synthetic frame has been counted twice.
    ids = [v["frame"] for r in [*runs, fresh] for v in r["values"]]
    require(len(set(ids)) == len(ids), "shared waveform")
    data = dict(
        simulation=record,
        program=program,
        suite=suite,
        replay=outcome,
        frames=len(ids),
        repeat=grade(program, fresh),
        preserved=len(suite["legacy"]),
    )
    return data


def reproduce(destination=None):
    checks = {}
    for name in ("divider", "resonance", "double"):
        r = rehearsal(name)
        checks[name] = r
        print(name, r["frames"], "synthetic frames", r["replay"], flush=True)
    s, raw, _, domain, _ = example("resonance")
    c = parse(s, raw)
    drift = schedule(c, domain)
    result = drift["certificate"]
    price, n = independent_price(c.spec, domain, seek(c, domain), result["ppm"])
    require(price == result["cost_us"], "exhaustive price differs")
    checks["cover"] = dict(**drift, independent_price=price, enumerated=n)
    checks["sweep"] = drift_examples()["sweep"]
    if destination:
        put_once(destination, pretty(checks))
    else:
        saved = read(ROOT / "rehearsal.json")
        require(saved["cover"] == checks["cover"], "different price record")
        for name in ("divider", "resonance", "double"):
            ref, now = saved[name], checks[name]
            for key in ("program", "replay", "frames", "preserved"):
                require(ref[key] == now[key], "different demonstration")
            for a, b in zip(
                [*ref["simulation"]["grades"], ref["repeat"]],
                [*now["simulation"]["grades"], now["repeat"]],
            ):
                require(
                    a["status"] == b["status"]
                    and all(
                        abs(a["results"][k]["retention"] - b["results"][k]["retention"]) < 1e-5
                        for k in ROLES
                    ),
                    "different capture",
                )
        for k in checks["sweep"]:
            for field, x in checks["sweep"][k].items():
                require(abs(x - saved["sweep"][k][field]) < 1e-10, "different drift replay")
    print(checks["sweep"], flush=True)
    return checks


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write", type=Path)
    reproduce(p.parse_args().write)
