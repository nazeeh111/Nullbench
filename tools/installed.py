"""Exercise discovery against a suite already strengthened twice.

This module can run a synthetic bench or re-read its evidence. It does not
actuate hardware. It cannot issue a field promotion.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.emulator import Emulated, demonstration_profile
from nullbench.field import fixed_from_capture
from nullbench.model import canonical, digest, load_case, read, require
from nullbench.plan import compile_search, verify_plan
from nullbench.rp import capture, inspect_capture, validate
from nullbench.search import replay
from tools.hunt import save_checked
from tools.population import inputs

ROOT = Path("output/installed")
DATA = Path("output/sequence/interior")


def export(out=ROOT, check=False):
    table = {}
    for d in inputs():
        name = d["spec"]["name"]
        example = {
            "format": "nullbench/1",
            "spec": d["spec"],
            "reference": d["reference"],
            "builds": {"control": d["reference"]},
        }
        plan = compile_search(example, d["old"])
        _, tones = validate(plan, demonstration_profile(plan), False)
        require(
            [t.to_dict() for t in tones] == d["old"]["legacy"] + d["old"]["added"],
            "lost saved addition",
        )
        table[name] = dict(
            plan_id=plan["id"],
            suite_id=digest(d["old"]),
            calls=plan["max_calls"],
            fixed=len(tones),
            installed_additions=len(d["old"]["added"]),
        )
        save_checked(out / "plans" / (name + ".plan.json"), plan, check)
    require(sum(x["installed_additions"] for x in table.values()) == 32, "different installation")
    save_checked(out / "plans/index.json", table, check)
    return table


def run(out=ROOT, check=False):
    plans = export(out, check)
    data = read(DATA / "case.json")
    _, ref, nets = load_case(data)
    initial = read(DATA / "four.suite.json")
    net = nets["interior"]
    records = {}

    def job(tag, command, role, seed, expected):
        profile = demonstration_profile(command, role)
        load = net if role == "dut" else ref
        profile.update(fixture="demo-match", dut="demo-" + role)
        validate(command, profile, False)
        save_checked(out / (tag + ".plan.json"), command, check)
        loc = out / "captures" / tag
        if not check:
            result = capture(command, profile, loc, fixture=Emulated(load, profile, seed))
            marker = read(loc / "intent.json")
        else:
            marker, result = inspect_capture(loc)
        require(
            marker["source"] == "synthetic"
            and marker["profile"] == profile
            and digest(marker["plan"]) == digest(command),
            "different capture",
        )
        run = result["derived"]
        require(run["outcome"] == expected, "unexpected synthetic decision " + tag)
        signals = run["readings"]
        records[tag] = dict(
            id=command["id"],
            traffic=result["traffic"],
            outcome=expected,
            fixed=len(command["fixed"]),
            tones=[x["tone"] for x in signals],
            received=len(signals),
            bursts=sum(len(r["fits"]) for r in signals),
        )
        print(tag, expected, len(signals), "settings", flush=True)
        return signals

    find = compile_search(data, initial)
    rows = job("discover", find, "dut", 17, "witness")
    n = len(find["fixed"])
    require(
        1 <= len(rows) - n <= find["max_calls"]
        and all(r["verdict"] == "pass" for r in rows[:n])
        and rows[-1]["verdict"] == "fail",
        "unsupported discovery",
    )
    last = rows[-1]
    after = {**initial, "added": initial["added"] + [last["tone"]]}
    fixed = fixed_from_capture(data, out / "captures/discover", initial, allow_synthetic=True)
    require(
        replay(data, after, net)["verdict"] == "fail"
        and replay(data, after, ref)["verdict"] == "pass",
        "confirmation disagrees with the model",
    )
    require(
        [t.to_dict() for t in verify_plan(fixed)[1]] == after["legacy"] + after["added"],
        "dropped installed setting",
    )
    repeat = job("repeat", fixed, "dut", 821, "witness")
    require(
        repeat[-1]["verdict"] == "fail" and all(x["verdict"] == "pass" for x in repeat[:-1]),
        "different witness",
    )
    c = job("control", fixed, "control", 193, "pass")
    done = job("upgraded", compile_search(data, after), "dut", 381, "legacy_blocked")
    require(
        len(done) == n + 1 and done[-1]["verdict"] == "fail", "search after blocked installation"
    )
    require(len({item["traffic"] for item in records.values()}) == 4, "nonunique transcripts")
    save_checked(out / "proposed.suite.json", after, check)
    report = dict(
        format="nullbench-installed-rehearsal/1",
        source="synthetic",
        field_receipts=0,
        prior_id=digest(initial),
        case_id=digest(data),
        plans_id=digest(plans),
        runs=records,
        purchase=last["tone"],
        cost_us=sum(r["cost_us"] for r in rows[n:]),
        discovery=round(last["gain"], 7),
        repeat=round(repeat[-1]["gain"], 7),
        control=round(c[-1]["gain"], 7),
        suite_id=digest(after),
        bursts=sum(t["bursts"] for t in records.values()),
    )
    save_checked(out / "summary.json", report, check)
    print(
        canonical(
            dict(purchase=report["purchase"], cost_us=report["cost_us"], bursts=report["bursts"])
        ),
        flush=True,
    )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT)
    a = p.parse_args()
    run(a.out, a.check)
