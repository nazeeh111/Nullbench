"""Exercise both low-pass batch plans on two fully synthetic receivers."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.emulator import Emulated, demonstration_profile
from nullbench.model import canonical, digest, load_case, read, require
from nullbench.rp import Replay, run_protocol, validate
from nullbench.storage import put_once
from tools.crossing import ROOT


def grade(plans, rows):
    require(len(rows) == len(plans) and rows, "all parts required")
    decisions = []
    for plan, record in zip(plans, rows):
        require(record["id"] == plan["id"], "different part")
        readings = record["readings"]
        require(
            [r["tone"] for r in readings]
            == [dict(hz=t["hz"], recipe=t["recipe"]) for t in plan["fixed"]],
            "settings do not match",
        )
        require(readings[0]["verdict"] == "pass", "1 kHz check blocked")
        decisions.extend(r["verdict"] for r in readings[1:])
    return (
        "fail"
        if "fail" in decisions
        else "pass"
        if all(q == "pass" for q in decisions)
        else "uncertain"
    )


def run_part(plan, role, net, seed):
    profile = demonstration_profile(plan, role)
    validate(plan, profile, False)
    sim = Emulated(net, profile, seed=seed)
    try:
        observed, events = run_protocol(plan, profile, sim)
        require(
            sim.bursts == sum(t["records"] for t in plan["fixed"])
            and all(sim.state[f"OUTPUT{i}:STATE"] == "OFF" for i in (1, 2)),
            "burst or shutdown mismatch",
        )
        replay = Replay(events)
        reviewed, readback = run_protocol(plan, profile, replay)
        require(observed == reviewed and events == readback, "trace replay mismatch")
        return dict(
            id=plan["id"],
            seed=seed,
            bursts=sim.bursts,
            operations=len(events),
            readings=[dict(tone=q["tone"], verdict=q["verdict"]) for q in reviewed["readings"]],
        )
    finally:
        sim.close()


def run(root, execute=True):
    case = read(root / "supplement.json")
    _, ref, nets = load_case(case)
    saved = root / "rehearsal.json"
    previous = None if execute else read(saved)
    count = 0
    tests = {}
    runs = 0
    for mode in ("nominal", "bounded"):
        batch = read(root / f"{mode}-batches.json")
        require(
            digest(read(root / f"{mode}.suite.json")) == batch["suite_id"]
            and batch["all_parts_required"],
            "wrong suite definition",
        )
        for label, names in (
            ("spot", [mode + ".plan.json"]),
            ("shared", [p["file"] for p in batch["parts"]]),
        ):
            plans = [read(root / name) for name in names]
            if label == "shared":
                require(
                    [p["id"] for p in plans] == [q["id"] for q in batch["parts"]],
                    "incorrect part list",
                )
            for role, net in (("dut", next(iter(nets.values()))), ("control", ref)):
                key = f"{mode}-{label}-{role}"
                records = []
                for index, plan in enumerate(plans):
                    validate(plan, demonstration_profile(plan, role), False)
                    seed = 2457 + runs
                    found = (
                        run_part(plan, role, net, seed)
                        if execute
                        else previous["sessions"][key]["parts"][index]
                    )
                    require(
                        found["seed"] == seed
                        and found["bursts"] == sum(t["records"] for t in plan["fixed"]),
                        "incorrect record count",
                    )
                    count += found["bursts"]
                    runs += 1
                    records.append(found)
                verdict = grade(plans, records)
                require(
                    verdict == ("fail" if role == "dut" else "pass"),
                    f"unexpected result {key} {verdict}",
                )
                tests[key] = dict(parts=records, outcome=verdict)
                if execute:
                    print(key, verdict, count, flush=True)
    report = dict(
        format="nullbench-sweep-rehearsal/1",
        source="synthetic protocol exercise",
        plans=runs,
        sessions=tests,
        bursts=count,
        raw_included=False,
    )
    if execute:
        put_once(saved, (canonical(report) + "\n").encode())
    require(report == read(saved), "changed protocol result")
    return report


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--root", type=Path, default=ROOT)
    a.add_argument(
        "--check", action="store_true", help="verify the reduced report without rerunning receivers"
    )
    args = a.parse_args()
    r = run(args.root, not args.check)
    print(r["plans"], "plans", r["bursts"], "emulated bursts")
