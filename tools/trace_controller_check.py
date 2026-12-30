"""Reproduce the complete autonomous controller rehearsal and fresh comparison.

Every waveform stays in the requested private work directory. No live
transport can be selected from this command.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench import rp
from nullbench.emulator import Emulated, demonstration_profile
from nullbench.model import canonical, read, require
from tools.trace_bench import capture, compile_program, inspect, summarize
from tools.trace_cases import demo, ridge
from tools.trace_delivery import solve
from tools.trace_rehearsal import pair

ROOT = Path("output/trace/controller")


def verify_summary(known, actual):
    # Raw frame identities and last-bit floating-point differences depend
    # on the platform. Compare the action, accounting and outcome exactly.
    for key in (
        "source",
        "field_confirmed",
        "records",
        "outcome",
        "calls",
        "installed_us",
        "additional_us",
        "grades",
    ):
        require(actual[key] == known[key], f"different controller result in {key}")
    for a, b in zip(known["steps"], actual["steps"], strict=True):
        require(
            all(a[k] == b[k] for k in ("after", "role", "settings")), "controller decisions changed"
        )


def run(root, check=False):
    require(
        not root.is_symlink() and (not root.exists() or root.is_dir()), "invalid rehearsal location"
    )
    parent, unit = ridge()
    program = compile_program(demo(), cap=6)
    results = {}
    for label, net, role, seed in [
        ("unit", unit, "dut", 485),
        ("control", parent["reference"], "control", 489),
    ]:
        profile = demonstration_profile(program["search"], role=role)
        dest = root / ("online-" + label)
        if check:
            marker, receipt = inspect(dest)
            require(
                marker["source"] == "synthetic"
                and marker["program"] == program
                and marker["profile"] == profile,
                "wrong trace rehearsal",
            )
        else:
            receipt = capture(program, profile, dest, fixture=Emulated(net, profile, seed=seed))
        actual = summarize("synthetic", receipt)
        verify_summary(read(ROOT / (label + ".json")), actual)
        results[label] = actual["outcome"]
        print(label, actual["outcome"], actual["calls"], "additional measurements", flush=True)
        if label == "unit":
            approved = solve(receipt["derived"]["trace"])
            schedule = approved["repeat-part1.plan.json"]
            require(
                len(approved["dispatch.json"]["repeat"]["plan_ids"]) == 1,
                "expected a single repeat",
            )
    dest = root / "new-confirm"
    _, confirmation = pair(schedule, parent, unit, 613102, dest, check)
    known = read(ROOT / "confirmation.json")
    for label in ("control", "dut"):
        for key in ("source", "settings", "grades", "frames", "cost_us"):
            require(known[label][key] == confirmation[label][key], "different repeat outcome")
    require(
        known["added"] == schedule["fixed"][-1]["hz"]
        and known["field_confirmed"] is False
        and known["plan"] == confirmation["plan"],
        "wrong repeat plan",
    )
    try:
        rp.confirm([dest / "control", dest / "dut"] * 2)
    except ValueError as exc:
        require("synthetic" in str(exc), "unexpected evidence error")
    else:
        raise ValueError("a synthetic capture was promoted")
    return dict(**results, replicated_hz=known["added"], field_confirmed=False, simulation=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, nargs="?", default=Path("build/trace-controller"))
    p.add_argument("--check", action="store_true", help="replay previously recorded samples only")
    a = p.parse_args()
    print(canonical(run(a.root, a.check)))
