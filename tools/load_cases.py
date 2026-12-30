"""Simulation side of Loadline. No circuit descriptions enter the planner."""

from __future__ import annotations

import math

from nullbench.model import circuit, digest, require, voltage
from tools.load_plan import MILLION, ROLES, STEPS, VERSION, parse, plan, table, validate


def loaded(net, r):
    """Append a physical resistance. The original net may include its own output parasitics."""
    if r is None:
        return circuit(net)
    names = {p[0] for p in net}
    tag = next(f"R{k}" for k in range(501, 521) if f"R{k}" not in names)
    return circuit([*net, [tag, "out", "0", float(r)]])


def z_at(net, h, r=10000):
    return r * (voltage(net, h) / voltage(loaded(net, r), h) - 1)


def retention(net, h, r):
    return abs(voltage(loaded(net, r), h) / voltage(net, h))


def series(net, elements):
    """A new open-ended terminal behind a passive two-terminal section."""
    names = {p[0] for p in net}
    nodes = {n for _, a, b, _ in net for n in (a, b)}
    tap = next(f"tap{i}" for i in range(13) if f"tap{i}" not in nodes)
    result = [[p, tap if a == "out" else a, tap if b == "out" else b, v] for p, a, b, v in net]
    for k, v in elements:
        tag = next(k + str(i) for i in range(700, 720) if k + str(i) not in names)
        names.add(tag)
        result.append([tag, tap, "out", v])
    return circuit(result)


def scale(net, factor):
    return circuit([[n, a, b, v / factor if n[0] == "C" else v * factor] for n, a, b, v in net])


def divider(z):
    return [["R1", "in", "out", 2 * z], ["R2", "out", "0", 2 * z]]


def demo_spec():
    return dict(
        format=VERSION,
        unit="divider",
        hz=[2000],
        a=dict(ohm=3900, ppm=50),
        b=dict(ohm=12000, ppm=50),
        check=dict(ohm=6800, ppm=50),
        raw_min_ppm=440000,
        raw_max_ppm=560000,
        minimum_ppm=860000,
        low_ohm=1200,
        high_ohm=3600,
        ppm=5000,
        source_mvpp=150,
        menu=[
            dict(ohm=r, switch_us=u)
            for r, u in [
                (1200, 2000),
                (3300, 3000),
                (3000, 4000),
                (2700, 6000),
                (2400, 8500),
                (2000, 14000),
                (1800, 16000),
            ]
        ],
        recipes=[
            dict(id="quick", records=2, guard_ppm=12000),
            dict(id="fine", records=5, guard_ppm=5000),
        ],
        timing=dict(settle_cycles=24, overhead_us=2400, transfer_us=30000),
    )


def fixture(h, role):
    return 0.74 - 0.08j, 0.13 + 0.04j


def decimal(x):
    return f"{x:.13f}"


def sample(spec, pair, calibration, *, perturb=None, radius=0.00002):
    """A separate simulator supplies the planner's only evidence, a measurement table."""
    validate(spec)
    for v in ROLES:
        require(len(circuit(pair[v])) <= 17, "reserve one element for the load")
    rows = []
    for h in spec["hz"]:
        for role in ROLES:
            gain, leak = calibration(h, role)
            for state in STEPS:
                r = None if state == "open" else spec[state]["ohm"]
                rad = radius(h, role, state) if callable(radius) else radius
                err = 0j
                if perturb is not None:
                    r, err = perturb(h, role, state, r, rad)
                m = gain * voltage(loaded(pair[role], r), h) + leak + err
                rows.append([h, role, state, decimal(m.real), decimal(m.imag), decimal(rad)])
    return table(rows)


def demo():
    spec = demo_spec()
    pair = dict(control=divider(180), dut=divider(540))
    return spec, sample(spec, pair, fixture), pair


def hidden():
    from tools.load_seek import FORMAT

    spec = demo_spec()
    spec.update(unit="resonator", hz=[8000, 12000, 17500, 26000], low_ohm=1300)
    spec["menu"][0]["ohm"] = 1300
    for k in ("a", "b", "check"):
        spec[k]["ppm"] = 1
    w, r, q = math.tau * 14137, 820, 20
    parts = [("R", r), ("L", r / (w * q)), ("C", q / (w * r))]
    pair = dict(control=divider(180), dut=series(divider(180), parts))
    domain = dict(
        format=FORMAT,
        low_hz=5000,
        high_hz=32000,
        control_cap_ohm=190,
        min_parallel_ohm=100,
        max_parallel_ohm=4000,
    )
    return spec, sample(spec, pair, fixture, radius=1e-6), pair, domain


def make_spec(net, hz):
    """A retrospective application contract, frozen using only the control."""
    require(len(circuit(net)) <= 16, "use a reference with at most 16 parts")
    amp = [abs(voltage(net, h)) for h in hz]
    bound = max(abs(z_at(net, h)) for h in hz)
    require(
        2.5 <= bound <= 40000 and min(amp) >= 0.025 and max(amp) < 4,
        "automatic fixture requires 2.5 to 40000 ohm peak impedance and 0.025 to 4 V/V",
    )
    step = math.ceil(6.6 * bound)
    spec = demo_spec()
    spec.update(
        unit="imported",
        hz=hz,
        low_ohm=step,
        high_ohm=3 * step,
        raw_min_ppm=math.floor(min(amp) * 0.74 * MILLION),
        raw_max_ppm=math.ceil(max(amp) * 1.25 * MILLION),
        a=dict(ohm=round(3.3 * step), ppm=50),
        b=dict(ohm=10 * step, ppm=50),
        check=dict(ohm=5 * step, ppm=50),
    )
    spec["menu"] = [
        dict(ohm=round(step * k / 10), switch_us=cost)
        for k, cost in [
            (10, 2000),
            (30, 3000),
            (25, 4000),
            (22, 6000),
            (20, 8500),
            (17, 12000),
            (14, 14500),
            (12, 18000),
        ]
    ]
    return validate(spec)


def simple(h, role):
    return 0.94 + 0.08j, 0.012 - 0.014j


def discover(net, hz=None):
    """Simulate an open-equivalent series edit and test the whole application contract.

    Select the largest admissible edit on a documented 16-value ladder using
    the simulated old checks. Only then ask the measurement-only planner to
    find a robust experiment. Report unsuccessful searches without retries.
    """
    spec = make_spec(net, hz if hz is not None else [1000, 4000, 12000, 27000, 67000])
    bound = spec["low_ohm"]
    eps = 0.000005
    trace = []
    selected = None
    for k in range(1, 17):
        delta = round(bound * k / 32, 5)
        pair = dict(control=net, dut=series(net, [("R", delta)]))
        raw = sample(spec, pair, simple, radius=eps)
        case = parse(spec, raw)
        legacy = all(v["decision"] == "pass" for v in case.legacy())
        ratios = [
            retention(pair["dut"], h, spec["a"]["ohm"] * (1 - spec["a"]["ppm"] / MILLION))
            for h in spec["hz"]
        ]
        clear = min(ratios) >= spec["minimum_ppm"] / MILLION
        trace.append(dict(series_ohm=delta, legacy=legacy, pilot_retention=clear))
        if legacy and clear:
            selected = spec, raw, pair
    require(selected is not None, "no admissible edit on this fixture")
    spec, raw, pair = selected
    cert = plan(parse(spec, raw), frontiers=False)
    return (
        spec,
        raw,
        pair,
        dict(
            tried=trace,
            edit_ohm=pair["dut"][-1][-1],
            case=cert["case"],
            action=cert["action"],
            reference=digest(net),
            status=cert["status"],
        ),
    )


def truth(spec, pair, h, r):
    """Direct circuit solves, independent of the algebra used to infer impedance."""
    return {
        role: retention(net, h, r * (1 + (1 if role == "dut" else -1) * spec["ppm"] / MILLION))
        for role, net in pair.items()
    }


def assess(spec, pair, action):
    h = action["hz"]
    r = action["ohm"]
    margin = next(v["guard_ppm"] for v in spec["recipes"] if v["id"] == action["recipe"])
    actual = truth(spec, pair, h, r)
    require(
        actual["control"] > (spec["minimum_ppm"] + 2 * margin) / MILLION
        and actual["dut"] < (spec["minimum_ppm"] - 2 * margin) / MILLION,
        "unsafe decision at a load extreme",
    )
    return actual
