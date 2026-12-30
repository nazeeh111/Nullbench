"""Exercise the full loop with generated two-channel samples and no hardware.

Only the independent waveform generator receives the hidden circuit.
Existing complete captures can be rechecked. An incomplete attempt is
preserved and requires a fresh run directory. No network transport is used.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.emulator import Emulated, demonstration_profile
from nullbench.model import digest, load_case, read, require
from nullbench.plan import compile_plan
from nullbench.rp import capture, inspect_capture
from nullbench.search import replay
from nullbench.storage import put_once
from tools.trace_cases import demo, ridge
from tools.trace_delivery import solve
from tools.trace_io import json_bytes


def acquire(plan, role, net, seed, dest, check=False):
    profile = demonstration_profile(plan, role=role)
    require(not dest.is_symlink(), "unexpected symlink")
    if dest.exists() or check:
        require(
            (dest / "result.json").is_file(),
            "missing or incomplete rehearsal. Preserve it and select a new run directory",
        )
        marker, result = inspect_capture(dest)
        require(
            marker["source"] == "synthetic"
            and marker["profile"] == profile
            and marker["plan"]["id"] == plan["id"],
            "previous attempt does not match",
        )
    else:
        double = Emulated(net, profile, seed=seed)
        result = capture(plan, profile, dest, fixture=double)
    rows = result["derived"]["readings"]
    require(
        [q["tone"] for q in rows] == [dict(hz=t["hz"], recipe=t["recipe"]) for t in plan["fixed"]],
        "emulator changed acquisition order",
    )
    require(all(row["verdict"] == "pass" for row in rows) or role == "dut", "control alarm")
    readings = [dict(**r["tone"], real=r["real"], imag=r["imag"], radius=r["guard"]) for r in rows]
    total = sum(len(r["fits"]) for r in rows)
    return readings, dict(
        source="synthetic",
        readings=digest(readings),
        frames=total,
        grades=[r["verdict"] for r in rows],
        settings=len(rows),
        cost_us=sum(t["cost_us"] for t in plan["fixed"]),
    )


def pair(plan, parent, unit, seed, dest, check):
    control, ref = acquire(plan, "control", parent["reference"], seed + 7, dest / "control", check)
    measured, dut = acquire(plan, "dut", unit, seed + 3, dest / "dut", check)
    require(len(control) == len(measured) and ref["readings"] != dut["readings"], "invalid pair")
    return measured, dict(plan=plan["id"], control=ref, dut=dut)


def run(root, check=False):
    data = demo()
    parent, unit = ridge()
    case = dict(format="nullbench/1", **parent, builds={"nominal": parent["reference"]})
    s, _, _ = load_case(case)
    prior = data["prior"]
    installed = prior["legacy"] + prior["added"]
    initial = compile_plan(case, prior)
    history = []
    require(not root.is_symlink(), "invalid run directory")
    settings = initial
    confirmation = None
    for i in range(6):
        readings, step = pair(settings, parent, unit, 482 + i * 251, root / f"search-{i}", check)
        require(
            [dict(hz=r["hz"], recipe=r["recipe"]) for r in readings[: len(installed)]] == installed,
            "installed checks changed",
        )
        files = solve({**data, "readings": readings})
        p = files["proof.json"]
        require(p["grades"] == step["dut"]["grades"], "protocol and exact grades disagree")
        step.update(role=p["role"], decision=digest(p), actions=files["dispatch.json"]["commands"])
        history.append(step)
        print(i, step["role"], step["actions"], step["dut"]["grades"][-1], flush=True)
        require(
            "trace-part1.plan.json" in files and len(files["dispatch.json"]["plan_ids"]) == 1,
            "no single acquisition available",
        )
        settings = files["trace-part1.plan.json"]
        if p["status"] == "observed_failure":
            candidate = files["candidate.suite.json"]
            require(
                candidate["added"][:-1] == prior["added"]
                and candidate["legacy"] == prior["legacy"],
                "only one decisive setting may be appended",
            )
            more, confirmation = pair(settings, parent, unit, 47825, root / "confirmation", check)
            require(
                confirmation["dut"]["grades"] == ["pass"] * len(installed) + ["fail"]
                and confirmation["dut"]["readings"] != step["dut"]["readings"],
                "fresh run did not confirm",
            )
            require(
                replay(case, prior, unit)["verdict"] == "pass"
                and replay(case, candidate, unit)["verdict"] == "fail"
                and replay(case, candidate, parent["reference"])["verdict"] == "pass",
                "independent model differs",
            )
            confirmation.update(added=candidate["added"][-1], suite=digest(candidate))
            break
        require(len(settings["fixed"]) > len(readings), "earlier exploratory measurements lost")
    require(confirmation is not None, "no simulated confirmation under the acquisition cap")
    acquisitions = history + [confirmation]
    summary = dict(
        format="nullbench-trace-rehearsal/1",
        simulation=True,
        field_confirmed=False,
        prior=digest(prior),
        history=history,
        confirmation=confirmation,
        unique_added=len(history[-1]["dut"]["grades"]) - len(installed),
        paired_cost_us=sum(t[role]["cost_us"] for t in acquisitions for role in ("control", "dut")),
        frames=sum(t[role]["frames"] for t in acquisitions for role in ("control", "dut")),
    )
    if not check:
        put_once(root / "summary.json", json_bytes(summary))
    require(read(root / "summary.json") == summary, "rehearsal readback differs")
    print(
        "Simulated confirmation",
        confirmation["added"],
        "across",
        summary["frames"],
        "record pairs",
        flush=True,
    )
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, nargs="?", default=Path("build/trace-rehearsal"))
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.root, a.check)
