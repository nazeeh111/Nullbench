"""Generate unfamiliar passive references and exactly one unreported modification.

This side of the test owns the netlist of the unknown circuit. No call to an
inverse solver takes it as input. These are stress cases, not a prevalence model.
"""

from __future__ import annotations

import itertools
import math
import random
from pathlib import Path

from nullbench.forest import Response, atlas
from nullbench.model import (
    Spec,
    circuit,
    decision,
    digest,
    read,
    require,
    voltage,
)
from nullbench.search import binding
from tools.evaluate import topology

LEGACY = [900, 2150, 4950, 8600, 18500, 27300, 39900]
FAMILIES = 12
STUDY_SEED = 137847
PILOT = 21081


def rng(*args):
    return random.Random(int(digest(list(args))[:18], 16))


def parents(seed):
    """Draw graph-disjoint grounded ladders with cross connections.

    Fixed nodes in, out, and 0 are preserved under relabeling. Only the
    reference and its nominal response may influence the requirement.
    """
    seen = {topology(read(path)["reference"]) for path in Path("bench/specs").glob("*/*.json")}
    if seed != PILOT:
        seen.update(p["graph"] for p in itertools.islice(parents(PILOT), 3))
    for i in range(FAMILIES):
        g = rng(seed, "reference", i)
        internal = 2 + i % 3
        sequence = ["in", *(f"p{j}" for j in range(1, internal + 1)), "out", "0"]
        for attempt in range(150):
            core = []

            def add(kind, a, b, value):
                name = kind + str(1 + sum(n.startswith(kind) for n, *_ in core))
                core.append([name, a, b, value])

            for u, v in zip(sequence[:-2], sequence[1:-1]):
                add("R", u, v, g.randint(66, 370))
            load = sum(v for n, a, b, v in core)
            add("R", "out", "0", round(load * g.uniform(0.5, 2.1), 4))
            candidates = [
                (a, b) for a, b in itertools.combinations(sequence, 2) if set((a, b)) != {"in", "0"}
            ]
            g.shuffle(candidates)
            for k in range(1 + (i // 3) % 3):
                a, b = candidates.pop()
                add("C", a, b, g.randint(87, 2990) * 1e-12)
            if i % 4 in (1, 2):
                a, b = candidates.pop()
                add("L", a, "tap", g.randint(170, 1500) * 1e-6)
                add("R", "tap", b, g.randint(750, 7000))
            if i % 4 in (0, 3):
                a, b = candidates.pop()
                add("R", a, b, g.randint(1890, 16000))
            net = core + [["R99", "out", "0", 1000000], ["C99", "out", "0", 4e-11]]
            code = topology(net)
            if code in seen:
                continue
            # Two disjoint application bands. Preserve the entire gap outside them.
            bands = []
            for label, lo, hi in (("low", 900, 9900), ("upper", 11100, 39900)):
                values = [abs(voltage(net, round(lo + (hi - lo) * j / 64))) for j in range(65)]
                bands.append(
                    dict(
                        label=label,
                        lo=lo,
                        hi=hi,
                        minimum=max(0, math.floor((min(values) - 0.075) * 1000) / 1000),
                        maximum=math.ceil((max(values) + 0.075) * 1000) / 1000,
                    )
                )
            spec = dict(
                name="unit",
                title="Loaded passive network",
                bands=bands,
                recipes=[
                    dict(name="quick", records=2, guard=0.012),
                    dict(name="fine", records=6, guard=0.004),
                ],
                fixed_us=20000,
                transfer_us=30000,
                settle_cycles=80,
                legacy=[dict(hz=h, recipe="quick") for h in LEGACY],
            )
            s = Spec.parse(spec)
            if not all(
                v == "pass"
                for rows in atlas(s, Response.from_net(net))["ranges"].values()
                for a, b, v in rows
            ):
                continue
            seen.add(code)
            yield dict(id=f"board{i + 1:02}", reference=net, spec=spec, graph=code)
            break
        else:
            raise ValueError("no new valid graph")


def modifications(parent, seed, kind, count=192):
    require(kind in ("link", "series"), "unknown mechanism")
    ref = parent["reference"]
    s = Spec.parse(parent["spec"])
    g = rng(seed, kind, parent["graph"])
    nodes = sorted({node for _, a, b, _ in ref for node in (a, b)})
    # Exclude the original two terminal attachments from this transfer.
    choices = [
        (a, b) for a, b in itertools.combinations(nodes, 2) if not {a, b} <= {"in", "out", "0"}
    ]
    branches = [i for i, (v, *_) in enumerate(ref) if v[0] == "R" and v != "R99"]
    for j in range(count):
        h = g.uniform(2650, 39000)
        if not any(b.lo + 250 < h < b.hi - 250 for b in s.bands):
            continue
        q = g.uniform(9, 67)
        net = [list(row) for row in ref]
        if kind == "link":
            u, v = g.choice(choices)
            r = g.uniform(51, 333)
            l = r * q / (math.tau * h)
            c = 1 / (math.tau * h * q * r)
            where = "link:" + u + "," + v
            nodes_new = [(u, "extra1"), ("extra1", "extra2"), ("extra2", v)]
        else:
            index = g.choice(branches)
            anchor = net[index]
            target = anchor[2]
            anchor[2] = "extra1"
            where = "series:" + anchor[0]
            r = g.uniform(1000, 9200)
            l = r / (q * math.tau * h)
            c = q / (r * math.tau * h)
            nodes_new = [("extra1", target)] * 3
        if not 1e-5 <= l <= 1 or not 1e-10 <= c <= 1e-4:
            continue
        added = [
            ["R81", *nodes_new[0], float(f"{r:.10g}")],
            ["L81", *nodes_new[1], float(f"{l:.10g}")],
            ["C81", *nodes_new[2], float(f"{c:.10g}")],
        ]
        net.extend(added)
        circuit(net)
        center = round(h)
        if decision(s.band(center), abs(voltage(net, center)), 0.04) != "fail":
            continue
        if any(decision(s.band(t.hz), abs(voltage(net, t.hz)), 0.017) != "pass" for t in s.legacy):
            continue
        return dict(tried=j + 1, kind=kind, where=where, net=net, center=center)
    return dict(kind=kind, tried=count, unavailable=True)


def observe(parent, net, tone, radius, seed):
    """Independent voltage solve and a reproducible bounded measurement error."""
    value = voltage(net, tone.hz)
    g = rng(seed, "phase", net, tone.to_dict())
    angle = g.uniform(-math.pi, math.pi)
    value += radius * g.uniform(0.2, 0.78) * complex(math.cos(angle), math.sin(angle))
    return dict(
        **tone.to_dict(), real=round(value.real, 10), imag=round(value.imag, 10), radius=radius
    )


def issue(parent, net, radius, seed):
    from tools.next_probe import DEFAULT, VERSION

    s = Spec.parse(parent["spec"])
    prior = dict(
        format="nullbench-suite/1",
        binding=binding(s, parent["reference"]),
        legacy=parent["spec"]["legacy"],
        added=[],
    )
    return dict(
        format=VERSION,
        spec=parent["spec"],
        reference=parent["reference"],
        domain=DEFAULT,
        mode="either",
        source_hz=0,
        prior=prior,
        readings=[observe(parent, net, t, radius, seed) for t in s.legacy],
    )


def ridge():
    """The narrow resonance missed by the original policy. Used only as a demo."""
    reference = [
        ["R1", "in", "out", 33],
        ["R2", "out", "0", 22000],
        ["L1", "out", "n1", 0.01],
        ["C1", "n1", "n2", 6.8e-9],
        ["R3", "n2", "0", 4700],
        ["R99", "out", "0", 1000000.0],
        ["C99", "out", "0", 4e-11],
    ]
    spec = dict(
        name="ridge",
        title="Damped shunt trap",
        bands=[dict(label="audio", lo=1000, hi=42000, minimum=0.93, maximum=1.04)],
        legacy=[dict(hz=h, recipe="quick") for h in [1000, 8000, 32000, 42000]],
        recipes=[
            dict(name="quick", guard=0.012, records=2),
            dict(name="fine", guard=0.004, records=6),
        ],
        settle_cycles=80,
        fixed_us=20000,
        transfer_us=30000,
    )
    parent = dict(reference=reference, spec=spec)
    unit = reference + [
        ["R4", "out", "aux0", 10],
        ["L2", "aux0", "aux1", 0.1],
        ["C2", "aux1", "0", 1e-9],
    ]
    return parent, unit


def demo(radius=0.0005):
    parent, net = ridge()
    data = issue(parent, net, radius, 502)
    g = random.Random(427)
    data["prior"]["added"] = [dict(hz=h, recipe="fine") for h in [24124, 21125, 19291, 16833]]
    data["readings"] = []
    for t in [*data["prior"]["legacy"], *data["prior"]["added"]]:
        v = voltage(net, t["hz"]) + 0.00030 * complex(
            g.uniform(-0.69, 0.69), g.uniform(-0.69, 0.69)
        )
        data["readings"].append(
            dict(**t, real=round(v.real, 10), imag=round(v.imag, 10), radius=radius)
        )
    return data
