"""Separate exact repetition from the search for a stronger permanent check."""

from __future__ import annotations

from fractions import Fraction as F

from nullbench.batches import offering
from nullbench.model import Tone, digest, require
from tools import covering, repeatability
from tools.fixed_trace import check_for_all, menu_rows, trial_set
from tools.inverse import compatible
from tools.next_probe import bounds_menu, has, point_as_record
from tools.trace_audit import verify_points


def portfolio(data, single, rounds=24):
    """Try several settings only after proving that a single setting is insufficient."""
    s, ref, installed, states, safe, *_ = repeatability.setup(data)
    record = dict(status="no_single", control=safe, cuts=list(single["cuts"]))
    fixed = trial_set(data, record, states, s, set(installed), rounds)
    return dict(fixed=fixed, cuts=record["cuts"][len(single["cuts"]) :])


def verify_portfolio(data, single, extra):
    s, ref, installed, states, safe, *_ = repeatability.setup(data)
    require(single["status"] == "impossible", "single measurement not ruled out")
    cuts = single["cuts"] + extra["cuts"]
    known = {state.link.name: state for state in states}
    for row in extra["cuts"]:
        st = known[row["site"]]
        pt = tuple(map(F, row["values"]))
        require(
            len(pt) == 3
            and all(a <= v <= b for v, (a, b) in zip(pt, st.domain.bounds()))
            and compatible(pt, st.tests),
            "unsupported repeat witness",
        )
        forced = bounds_menu(s, st.link.response(pt), data["source_hz"], False, safe)
        require(
            digest(row) == digest(point_as_record(ref, st.link, pt, forced)),
            "incorrect repeat coverage",
        )
    rows = menu_rows(cuts, set(installed))
    proposal = extra["fixed"]
    if proposal["status"] == "impossible":
        require(
            not any(rows[str(proposal["obstruction"])].values()) and not proposal.get("tests"),
            "invalid impossibility",
        )
        return
    floor = covering.verify(data["spec"], rows, rows, proposal["bound"])
    require(proposal["lower_us"] == floor, "repeat lower bound changed")
    if not proposal.get("tests"):
        require(proposal["status"] == "open", "missing fixed set")
        return
    ts = [Tone(v["hz"], v["recipe"]) for v in proposal["tests"]]
    require(
        1 < len(ts) == len(set(ts))
        and all(has(safe, t) and t not in installed for t in ts)
        and [s.describe(t) for t in ts] == proposal["tests"]
        and sum(map(s.cost, ts)) == proposal["cost_us"] == floor
        and proposal["status"] == "optimal",
        "invalid replay proposal",
    )
    require(check_for_all(states, s, ts, data["source_hz"])[0] == "empty", "repeat can miss")


def check(data, report):
    single = report["single"]
    repeatability.verify(data, single)
    extra = report["portfolio"]
    if extra is not None:
        verify_portfolio(data, single, extra)
    target = repeatability.preferred(single)
    expected = [target] if target else (extra or {}).get("fixed", {}).get("tests", [])
    require(report["tests"] == expected, "repeat proposal changed")
    verify_points(data, dict(cuts=single["cuts"] + (extra or {}).get("cuts", [])))


def study(data):
    single = repeatability.certificate(data)
    target = repeatability.preferred(single)
    extra = None
    if single["status"] == "impossible":
        extra = portfolio(data, single)
    tests = [target] if target else (extra or {}).get("fixed", {}).get("tests", [])
    result = dict(format="nullbench-repeat/1", single=single, portfolio=extra, tests=tests)
    check(data, result)
    return result


def handoff(files):
    data = files["trace.json"]
    result = study(data)
    files["repeat.json"] = result
    q = result["single"]
    tests = result["tests"]
    info = dict(
        status=q["status"],
        original_may_escape=q["obstruction"] is not None,
        observed=q["observed"],
        tests=tests,
        cost_us=sum(t["cost_us"] for t in tests),
        direct=bool(q["direct"] and tests == [q["direct"]]),
        plan_ids=[],
        batch_us=None,
        hardware_limit=None,
        set_status=result["portfolio"]["fixed"]["status"] if result["portfolio"] else None,
    )
    if tests:
        prior = data["prior"]
        tones = [Tone(t["hz"], t["recipe"]).to_dict() for t in tests]
        suite = {**prior, "added": prior["added"] + tones}
        files["repeat.suite.json"] = suite
        try:
            candidates = dict(offering(files["case.json"], suite, "repeat"))
        except ValueError as problem:
            info["hardware_limit"] = str(problem)
        else:
            files.update(candidates)
            batch = files["repeat-batches.json"]
            info.update(batch_us=batch["cost_us"], plan_ids=[p["id"] for p in batch["parts"]])
    return info
