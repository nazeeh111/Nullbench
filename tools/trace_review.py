"""Replay the Trace studies, including the two separate regression repairs.

Standard-library mode checks stored trial counts, grades and measured
evidence, simulates all saved agent actions again, regenerates the two
repairs and verifies their certificates. Optional --ngspice also reruns
the independent AC and C++ price checks on Ridge and both repairs.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import tempfile
from pathlib import Path

from nullbench.model import Spec, Tone, canonical, digest, read, require
from nullbench.search import replay
from tools import (
    arena,
    driver_trial,
    long_trial,
    precision,
    precision_trial,
    repeat_trial,
    resonance_trial,
    trace_trial,
)
from tools.stable_suite import check
from tools.trace_audit import external, numeric_prices, toolchain
from tools.trace_cases import demo
from tools.trace_delivery import solve

ROOT = Path("output/trace")


def cases():
    """Generate the same two boundary examples from the respective frozen sources."""
    result = read(ROOT / "arena/new-inverse.json")
    tag = "single"
    j, entry = next(
        (i, r) for i, r in enumerate(result["records"]) if r["outcome"] == "unconfirmed"
    )
    task = next(
        t for i, t in enumerate(arena.suite(result["settings"]["seed"], "standard")) if i == j
    )
    arena.replay(task, {k: v for k, v in entry.items() if k != "external"})
    yield tag, task.trace, task.net
    _, parent, truth = next(
        (n, p, t) for n, p, t in repeat_trial.candidates() if n == "board12-series"
    )
    yield "sequence", repeat_trial.marginal(parent, truth), truth["net"]


def repairs(exe=None):
    summary = {}
    with contextlib.ExitStack() as stack:
        if exe:
            Path(".work").mkdir(exist_ok=True)
            binary = toolchain(
                stack.enter_context(
                    tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True)
                )
            )
        for tag, data, hidden in cases():
            stored = read(ROOT / "repairs" / (tag + ".json"))
            files = solve(data)
            q = files["repeat.json"]
            check(data, q)
            info = files["dispatch.json"]["repeat"]
            tests = q["tests"]
            case = files["case.json"]
            require(
                stored["input_id"] == digest(data)
                and stored["proof"] == digest(q)
                and stored["tests"] == tests
                and stored["cost_us"] == info["cost_us"]
                and info["original_may_escape"]
                and info["plan_ids"],
                "repeat example changed",
            )
            suite = files["repeat.suite.json"]
            require(
                replay(case, suite, case["reference"])["verdict"] == "pass"
                and replay(case, data["prior"], hidden)["verdict"] == "pass",
                "failed prerequisite",
            )
            s = Spec.parse(case["spec"])
            measured = replay(case, suite, hidden)
            gains = [r["gain"] for r in measured["readings"][len(s.legacy) :]]
            require(
                measured["verdict"] == "fail"
                and stored["grades"] == [r["verdict"] for r in measured["readings"]]
                and len(gains) == len(stored["gains"]) == len(tests)
                and all(abs(a - b) < 1e-10 for a, b in zip(gains, stored["gains"])),
                "replay disagrees",
            )
            summary[tag] = dict(
                status=info["set_status"] or info["status"],
                hz=[t["hz"] for t in tests],
                cost_us=info["cost_us"],
            )
            if exe:
                cuts = q["single"]["cuts"] + (q["portfolio"] or {}).get("cuts", [])
                tones = set(s.legacy) | {
                    Tone(t["hz"], t["recipe"]) for t in tests + [info["observed"]]
                }
                fresh = external(
                    exe, {"healthy": (data["reference"], tones), "unit": (hidden, tones)}
                )
                require(fresh["points"] == stored["ac"]["points"], "AC settings missing")
                if tag == "single":
                    price = repeat_trial.numerical(
                        binary, data, dict(cuts=cuts, floor_us=info["cost_us"])
                    )
                else:
                    base = {**data, "readings": data["readings"][: len(s.legacy)]}
                    price = numeric_prices(
                        binary, base, dict(cuts=cuts, fixed=dict(lower_us=info["cost_us"]))
                    )
                require(
                    price == stored["price_check"] and price["agrees"],
                    "independent repeat price differs",
                )
                summary[tag].update(phasors=fresh["points"], price_verified=True)
    return summary


def recordings():
    """Reconcile every agent purchase with the already released derived records."""
    import random

    result = read(ROOT / "arena/recorded.json")
    require(
        result["settings"]
        == dict(task="impedance", order=127, limit=None, seed=None, precision=None, external=False),
        "unexpected archive task",
    )
    records = iter(result["records"])
    for name in list(driver_trial.MEMBERS)[1:]:
        choices, validation = resonance_trial.original_data(name)
        walks = read(ROOT / "resonance" / name / "search.json")["journeys"]
        repeat = read(ROOT / "resonance" / name / "repeat.json")["repeats"]
        items = list(resonance_trial.eligible(choices).items())
        random.Random(127).shuffle(items)
        for key, choice in items:
            item = next(records)
            old = choice["action"]["sites"]
            stream = object.__new__(arena.Impedance)
            stream.old = old
            stream.values = dict(zip(old, choice["old"], strict=True))
            stream.scale = choice["action"]["scale"]
            expected = dict(
                id=digest([choices["member"], key, choice["old"]]),
                instrument="archived voltage and current",
                initial=digest(stream.visible()),
                purchases=0,
                spent_us=0,
                events=[],
                positive=bool(
                    validation["records"][key]["observations"]["seed0"]["grid"].get("fail")
                ),
                repeat=None,
                outcome="exhausted",
            )
            for i, (h, v) in enumerate(walks[key]["rational"]):
                state = dict(
                    format="nullbench-purchase/1",
                    task="impedance",
                    purchases=i,
                    remaining=8 - i,
                    spent_us=expected["spent_us"],
                    **stream.visible(),
                )
                amount = resonance_trial.cost(h)
                verdict = arena.grade(v, stream.scale)
                expected["events"].append(
                    dict(state=digest(state), action=dict(hz=h), cost_us=amount, verdict=verdict)
                )
                expected["spent_us"] += amount
                expected["purchases"] += 1
                stream.values[h] = v
                if verdict == "fail":
                    expected["outcome"] = "witness"
                    expected["repeat"] = {}
                    for k in ("seed1", "sweep"):
                        q = repeat[key].get(k)
                        expected["repeat"][k] = (
                            "absent"
                            if not q
                            else "original_blocked"
                            if arena.screen(q["before"], stream.scale) != "pass"
                            else arena.grade(q["after"][str(h)], stream.scale)
                        )
            expected["final"] = digest(stream.visible())
            require(digest(item) == digest(expected), "archive receipt cannot be reconstructed")
    require(
        next(records, None) is None and result["score"] == arena.scores(result["records"]),
        "extra group or changed grade",
    )
    return result["score"]


def arena_scores():
    score = {}
    for track in ("standard", "new"):
        seed = 8031964 if track == "new" else arena.STUDY_SEED
        for method in ("inverse", "rational"):
            tag = track + "-" + method
            receipt = read(ROOT / "arena" / (tag + ".json"))
            config = dict(
                task="transfer",
                order=127,
                limit=None,
                seed=seed,
                precision="standard",
                external=track == "new",
            )
            require(receipt["settings"] == config, "unexpected challenge options")
            # Only the two independent geometry studies and explicit --ngspice
            # checks rerun simulators. Here the same actions are regraded locally.
            for task, row in zip(arena.suite(seed, "standard"), receipt["records"], strict=True):
                require(("external" in row) == config["external"], "changed simulator coverage")
                values = {k: v for k, v in row.items() if k != "external"}
                arena.replay(task, values)
                if config["external"]:
                    require(
                        row["external"]["points"] == 2 * len({t.hz for t in task.seen})
                        and row["external"]["worst_error"] < 1e-7,
                        "wrong independent replay count",
                    )
            require(receipt["score"] == arena.scores(receipt["records"]), "different score")
            score[tag] = receipt["score"]
    score["recorded"] = recordings()
    return score


def ridge_review(exe=None):
    """Rebuild the example from the displayed observations, with an optional separate grid engine."""
    from tools.trace_audit import check as check_points

    data = demo()
    files = solve(data)
    proof = files["proof.json"]
    q = read(ROOT / "ridge.json")
    require(
        q["input_id"] == digest(data)
        and q["proof_id"] == digest(proof)
        and q["observations"] == len(data["readings"])
        and q["settings"] == proof["fixed"]["tests"]
        and q["fixed"] == proof["fixed"]["cost_us"]
        and q["status"] == "optimal" == proof["fixed"]["status"]
        and q["low"] == proof["fixed"]["lower_us"] == q["price_check"]["lower_us"]
        and q["total"] == files["dispatch.json"]["batch_us"]
        and q["price_check"]["agrees"]
        and q["price_check"]["interval_differences"] == 0,
        "different Ridge plan or price",
    )
    if exe:
        Path(".work").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as folder:
            test = numeric_prices(toolchain(folder), data, proof)
            require(test == q["price_check"], "Ridge numerical sweep differs")
        points = check_points(data, proof, exe)
        require(
            points["phasors"]["points"] == q["external"]["phasors"]["points"]
            and points["maximum_example_excess"] < 1e-8,
            "Ridge AC replay differs",
        )
    return dict(cost_us=q["fixed"], full_us=q["total"], external_rerun=bool(exe))


def review(exe=None, full=False):
    with contextlib.redirect_stdout(io.StringIO()):
        graph = trace_trial.present(trace_trial.ROOT)
        drivers = driver_trial.aggregate(driver_trial.ROOT)
        impedance = resonance_trial.aggregate(full=full)
        long_records = long_trial.aggregate(full=full)
        bridges = precision_trial.aggregate(precision_trial.ROOT)
        repeats = repeat_trial.aggregate(repeat_trial.ROOT)
    for label, radius in [("middle", 0.0005), ("wide", 0.012)]:
        data = demo(radius)
        p = read(ROOT / "calibration" / (label + ".json"))
        require(precision.verify(data, p)["exhaustive"], "incomplete calibration proof")
        if full:
            require(
                digest(p) == digest(precision.optimize(data, p["target"])),
                "calibration study changed",
            )
    agents = arena_scores()
    for method in ("inverse", "rational"):
        agent = agents["standard-" + method]
        measured = graph["conditions"]["standard"]["methods"][method]
        require(
            agent["caught"] == measured["verified"]
            and agent["cost_us"] == measured["total_us"]
            and agent["first"] == measured["first"],
            "agent comparison disagrees",
        )
    record = agents["recorded"]
    archived = impedance["transfer"]["methods"]["rational"]
    require(
        record["caught"] == archived["hits"]
        and record["both_repeats"] == archived["both"]
        and record["cost_us"] == archived["cost_us"],
        "archived prices or hits differ",
    )
    replay_info = read(ROOT / "rehearsal.json")
    require(
        replay_info["simulation"]
        and not replay_info["field_confirmed"]
        and replay_info["confirmation"]["dut"]["grades"] == ["pass"] * 8 + ["fail"]
        and replay_info["confirmation"]["control"]["grades"] == ["pass"] * 9,
        "invalid simulated evidence",
    )
    return dict(
        format="nullbench-trace-review/1",
        episodes=graph["episodes"],
        measurements=drivers["transfer"]["counts"],
        long_records=long_records["counts"],
        agents=agents,
        bridge=bridges["modified"],
        repeats=repeats["status"],
        repairs=repairs(exe),
        ridge=ridge_review(exe),
        simulated_frame_pairs=replay_info["frames"],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--example", choices=["single", "sequence"], help="emit the measured input before a repair"
    )
    p.add_argument("--ngspice", help="also run the independent simulator and price checks")
    p.add_argument(
        "--full", action="store_true", help="also replay adaptive impedance proposals (NumPy)"
    )
    a = p.parse_args()
    if a.example:
        data = next(d for tag, d, unit in cases() if tag == a.example)
        print(canonical(data))
    else:
        print(canonical(review(a.ngspice, a.full)))


if __name__ == "__main__":
    main()
