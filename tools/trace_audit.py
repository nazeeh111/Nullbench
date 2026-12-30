"""A different numerical path for the inverse experiment and its price witnesses."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from copy import deepcopy
from pathlib import Path

from nullbench.model import Spec, Tone, digest, require, spice, voltage
from tools import audit
from tools.census import run_program
from tools.spicecheck import run_deck


def verify_points(data, report):
    """Check rounded examples against a separately stamped passive network."""
    worst = 0.0
    for example in report.get("cuts", []):
        for r in data["readings"]:
            z = voltage(example["example"], r["hz"])
            err = abs(z - complex(r["real"], r["imag"])) - r["radius"]
            require(err <= 1e-8, "rounded price witness has an inconsistent voltage")
            worst = max(err, worst)
    return worst


def external(executable, by_name):
    """Regenerate passive decks from validated primitives and compare both quadratures."""
    exe, engine = run_program(executable)
    Path(".work").mkdir(exist_ok=True)
    worst = 0
    points = 0
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as path:
        cwd = Path(path).resolve()
        (cwd / "spinit").touch()
        env = dict(SPICE_SCRIPTS=str(cwd), HOME=str(cwd), LC_ALL="C", PATH=os.defpath)
        for label, (net, tones) in by_name.items():
            deck = spice(net, tones).replace("frequency vm(out)", "frequency vr(out) vi(out)")
            body = run_deck(str(exe), cwd, env, deck)
            results = re.findall(
                r"(?m)^frequency\s*=\s*([+\-\deE.]+),([+\-\deE.]+)\s+vr\(out\)\s*=\s*([+\-\deE.]+)\s+vi\(out\)\s*=\s*([+\-\deE.]+)",
                body,
            )
            expected = sorted({t.hz for t in tones})
            require(len(expected) == len(results) > 0, "incomplete simulator phasors")
            for key, (freq, unused, re_part, im_part) in zip(expected, results, strict=True):
                require(float(freq) == key and float(unused) == 0, "wrong AC frequency")
                discrepancy = abs(voltage(net, key) - complex(float(re_part), float(im_part)))
                require(discrepancy < 1e-7, f"solver disagreement in {label} at {key} Hz")
                worst = max(worst, discrepancy)
                points += 1
    return dict(engine=engine, points=points, decks=len(by_name), worst_error=round(worst, 14))


def candidates(data, report):
    tests = [Tone(r["hz"], r["recipe"]) for r in data["readings"]]
    stages = report.get("fixed", {}).get("tests") or (
        [report["action"]] if report.get("action") else []
    )
    tests += [Tone(r["hz"], r["recipe"]) for r in stages]
    return {
        "reference": (data["reference"], tests),
        **{
            "model-" + str(i): (row["example"], tests)
            for i, row in enumerate(report.get("cuts", []))
        },
    }


def toolchain(folder):
    source = Path("tools/sweep.cpp")
    binary = (Path(folder) / "trace-sweep").resolve()
    require(not binary.exists(), "fresh compiler destination required")
    subprocess.run(
        ["c++", "-std=c++17", "-O3", str(source), "-o", str(binary)], timeout=150, check=True
    )
    return binary


def numeric_prices(binary, data, report, unknown=None):
    """Exhaustive sweep plus a forward dynamic program, independent of the solver's recursion."""
    spec = deepcopy(data["spec"])
    cfg = Spec.parse(spec)
    require(
        data["source_hz"] == 0, "the independent grid check uses calibrated integer frequencies"
    )
    for r in spec["recipes"]:
        r["guard"] *= 2
    proposals = report.get("cuts", [])
    built = {f"model{j}": x["example"] for j, x in enumerate(proposals)}
    if unknown is not None:
        built["dut"] = unknown
    # A lossless L-C junction has a zero star sum exactly at resonance.
    # Introduce the C side before the R side of each extra three-part path,
    # so reverse elimination collapses the damped junction first. No element
    # or electrical connection changes, including the parent node order.
    length = len(data["reference"])
    ordered = {key: net[:length] + list(reversed(net[length:])) for key, net in built.items()}
    grid = audit.sweep(binary, dict(reference=data["reference"], builds=ordered, spec=spec))
    blocked = {(r["hz"], r["recipe"]) for r in data["readings"]}
    cheapest = {}
    target = (1 << len(proposals)) - 1
    diffs = 0
    for recipe in cfg.recipes:
        k = recipe.name
        # Sweep the independent interval endpoints, including each omitted tone.
        marks = set()
        for runs in grid.values():
            intervals = runs[k]
            require(
                sum(b - a + 1 for a, b, _ in intervals) == sum(b.hi - b.lo + 1 for b in cfg.bands),
                "missing direct labels",
            )
            for a, b, value in intervals:
                marks.update((a, b + 1))
        for row in proposals:
            for a, b in row["forced"][k]:
                marks.update((a, b + 1))
        for h, profile in blocked:
            if k == profile:
                marks.update((h, h + 1))
        ordering = sorted(marks)
        for lo, end in zip(ordering, ordering[1:]):
            h = end - 1
            if not any(b.lo <= h <= b.hi for b in cfg.bands):
                continue
            t = dict(hz=h, recipe=k)
            control = audit.at(grid["reference"], t) == "pass"
            mask = 0
            for i, row in enumerate(proposals):
                actual = control and audit.at(grid["model" + str(i)], t) == "fail"
                expected = any(a <= h <= b for a, b in row["forced"][k])
                if actual != expected:
                    # The exported decimal netlist may have rounded a limiting
                    # example onto a threshold. Keep it visible, never patch it.
                    diffs += end - lo
                if actual:
                    mask |= 1 << i
            if mask and (h, k) not in blocked:
                cost = audit.price(data["spec"], h, k)
                cheapest[mask] = min(cost, cheapest.get(mask, cost))
    all_seen = 0
    for m in cheapest:
        all_seen |= m
    price = audit.min_cost(target, cheapest) if all_seen == target else None
    expected = report.get("fixed", {}).get("lower_us")
    if proposals and diffs == 0:
        require(price == expected, "independent fixed price differs")
    return dict(
        profile_evaluations=cfg.size * len(grid),
        models=len(grid),
        interval_differences=diffs,
        lower_us=price,
        agrees=price == expected if proposals else None,
        oracle=None if unknown is None else digest(grid["dut"]),
    )


def check(data, report, ngspice=None):
    results = dict(maximum_example_excess=round(verify_points(data, report), 14))
    if ngspice:
        results["phasors"] = external(ngspice, candidates(data, report))
    return results
