"""Graph-disjoint analog diagnosis trial with external AC and direct price checks."""

from __future__ import annotations

import argparse
import hashlib
import tempfile
from collections import Counter
from pathlib import Path

from nullbench.agent import Reading, Session
from nullbench.forest import TAU
from nullbench.model import (
    Spec,
    Tone,
    canonical,
    decision,
    digest,
    read,
    require,
    voltage,
)
from nullbench.storage import put_once
from tools.fixed_trace import plan, verify
from tools.inverse import frac
from tools.next_probe import context, grade, infer
from tools.trace_audit import external, numeric_prices, toolchain, verify_points
from tools.trace_cases import (
    FAMILIES,
    STUDY_SEED,
    issue,
    modifications,
    observe,
    parents,
)

ROOT = Path("output/trace/circuits")
LOCK = Path("bench/trace-lock.json")
RADII = {"calibrated": 0.0003, "standard": 0.012}
PROTOCOL = (
    "docs/TRACE-PROTOCOL.md",
    "tools/trace_cases.py",
    "tools/trace_trial.py",
    "tools/trace_audit.py",
    "tools/inverse.py",
    "tools/next_probe.py",
    "tools/fixed_trace.py",
    "tools/branch_box.py",
    "tools/covering.py",
    "tools/audit.py",
    "tools/sweep.cpp",
    "nullbench/forest.py",
    "nullbench/agent.py",
    "nullbench/model.py",
    "nullbench/search.py",
    "tools/evaluate.py",
)


def cfg():
    return dict(
        format="nullbench-trace-protocol/1",
        seed=STUDY_SEED,
        files={p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in PROTOCOL},
    )


def protocol():
    d = read(LOCK)
    require(cfg() == d, "inverse trial inputs changed")
    return digest(d)


def cases(seed):
    for p in parents(seed):
        yield p, dict(kind="reference", net=p["reference"], tried=0)
        for kind in ("link", "series"):
            yield p, modifications(p, seed, kind)


def choose_rows(data, truth):
    """Check the unknown unit against the computed enclosure using its actual component values."""
    s, ref, _, rows, ranges = context(data)
    states, _, base = infer(s, ref, rows, ranges, data["mode"])
    if truth["kind"] == "reference":
        require(base, "nominal omitted")
        return
    st = next((q for q in states if q.link.name == truth["where"]), None)
    require(st is not None, "actual placement lost")
    r, l, c = [frac(p[-1]) for p in truth["net"][-3:]]
    point = (
        (r, TAU * l, 1 / (TAU * c)) if truth["kind"] == "link" else (1 / r, TAU * c, 1 / (TAU * l))
    )
    require(
        all(t.residual(point) <= 0 for t in st.tests),
        "true parameters disagree with generated observations",
    )
    for box in (st.domain, st.box):
        require(
            all(a <= x <= b for x, (a, b) in zip(point, box.bounds(), strict=True)),
            "actual range lost",
        )
        verts = box.vertices
        products = []
        x, y = point[1:]
        for (u, v), (w, z) in zip(verts, verts[1:] + verts[:1], strict=True):
            products.append((x - u) * (z - v) - (y - v) * (w - u))
        require(
            all(t >= 0 for t in products) or all(t <= 0 for t in products),
            "true point outside polygon",
        )


def evaluate_reading(s, net, t, v):
    g = s.recipe(t.recipe).guard
    status = grade(s.band(t.hz), frac(v["real"]), frac(v["imag"]), frac(max(v["radius"], g)))
    if status == "fail":
        require(
            decision(s.band(t.hz), abs(voltage(net, t.hz)), g) == "fail",
            "unsupported measured failure",
        )
    return status


def baselines(parent, truth, radius, seed, policy):
    s = Spec.parse(parent["spec"])

    def measure(t):
        guard = s.recipe(t.recipe).guard
        row = observe(parent, truth["net"], t, min(radius, guard), seed)
        return Reading(t, row["real"], row["imag"], guard)

    session = Session(s, measure, max_calls=4, budget=3000000)
    state = session.run(policy, 17)
    items = [x.tone for x in session.readings[len(s.legacy) :]]
    success = state["outcome"] == "witness"
    if success:
        t = items[-1]
        require(
            decision(s.band(t.hz), abs(voltage(truth["net"], t.hz)), s.recipe(t.recipe).guard)
            == "fail",
            "baseline unsupported",
        )
    return dict(
        verified=success,
        calls=len(items),
        spent_us=session.spent,
        path=[t.to_dict() for t in items],
    )


def evaluate(parent, truth, radius, seed, *, binary=None, ngspice=None):
    data = issue(parent, truth["net"], radius, seed)
    s = Spec.parse(parent["spec"])
    observed = data["readings"]
    result = dict(probes=[], first=None, verified=False, spent_us=0, initial_id=digest(data))
    visited = set(s.legacy)
    if "center" in truth:
        visited.add(Tone(truth["center"], "quick"))
    prior = truth["net"]
    for turn in range(4):
        response = plan(data, limit=12, rounds=12)
        verify(data, response)
        choose_rows(data, truth)
        worst = verify_points(data, response)
        if not turn:
            result.update(
                first=dict(
                    status=response["status"],
                    role=response["role"],
                    fixed=response.get("fixed", {}).get("status"),
                    locations=len(response.get("remaining", [])),
                    proposed=response.get("action"),
                    fixed_tests=response.get("fixed", {}).get("tests", []),
                    fixed_us=response.get("fixed", {}).get("cost_us"),
                    lower_us=response.get("fixed", {}).get("lower_us"),
                    witnesses=len(response.get("cuts", [])),
                    max_excess=round(worst, 14),
                    proof=digest(response),
                )
            )
            if binary:
                result["price_check"] = numeric_prices(binary, data, response, prior)
        fixed = response.get("fixed", {}).get("tests", [])
        actions = fixed or ([response["action"]] if response.get("action") else [])
        if not actions:
            break
        for a in actions:
            visited.add(Tone(a["hz"], a["recipe"]))
        before = len(result["probes"])
        for a in actions:
            if len(result["probes"]) >= 4:
                break
            t = Tone(a["hz"], a["recipe"])
            reading = observe(parent, prior, t, min(radius, s.recipe(t.recipe).guard), seed)
            outcome = evaluate_reading(s, prior, t, reading)
            result["spent_us"] += s.cost(t)
            result["probes"].append(dict(tone=t.to_dict(), grade=outcome, role=response["role"]))
            observed.append(reading)
            if outcome == "fail":
                result["verified"] = True
                break
        if fixed and before + len(fixed) <= 4:
            require(result["verified"], "certificate failed on withheld unit")
        if result["verified"] or len(result["probes"]) >= 4:
            break
    result["calls"] = len(result["probes"])
    if truth["kind"] == "reference":
        require(not result["verified"], "control alarm")
    result["baselines"] = {
        policy: baselines(parent, truth, radius, seed, policy) for policy in ("rational", "edges")
    }
    for item in result["baselines"].values():
        visited.update(Tone(**q) for q in item["path"])
    if ngspice:
        result["external"] = external(
            ngspice, dict(control=(parent["reference"], visited), unknown=(prior, visited))
        )
    return result


def summary(rows):
    results = {}
    for label in RADII:
        subset = [v for v in rows.values() if v.get("precision") == label]
        known = [v for v in subset if v["kind"] != "reference"]
        blocked = [r for r in known if r["first"]["status"] == "installed_blocked"]
        eligible = [r for r in known if r not in blocked]
        controls = [r for r in subset if r["kind"] == "reference"]
        methods = {}
        for p in ("inverse", "rational", "edges"):
            get = lambda r, p=p: r if p == "inverse" else r["baselines"][p]
            hits = [get(r) for r in eligible if get(r)["verified"]]
            methods[p] = dict(
                verified=len(hits),
                first=sum(v["calls"] == 1 for v in hits),
                detection_by_purchase=[sum(v["calls"] <= j for v in hits) for j in range(1, 5)],
                alarms=sum(get(r)["verified"] for r in controls),
                total_us=sum(get(r)["spent_us"] for r in eligible + controls),
            )
        fixed = Counter((v["first"]["fixed"] or "abstain") for v in eligible)
        results[label] = dict(
            controls=len(controls),
            eligible=len(eligible),
            initial_blocked=len(blocked),
            first_fixed=dict(fixed),
            single_location=sum(v["first"]["locations"] == 1 for v in eligible),
            methods=methods,
        )
    return results


def present(root, checks=True):
    records = {}
    for p, c in cases(STUDY_SEED):
        label = p["id"] + "-" + c["kind"]
        q = read(root / (label + ".json"))
        require(q["case"] == digest([p, c]) and q["lock"] == protocol(), "different case")
        for tag, entry in q["trials"].items():
            require(
                tag in RADII
                and entry["initial_id"] == digest(issue(p, c["net"], RADII[tag], STUDY_SEED)),
                "changed public example",
            )
            records[label + "-" + tag] = dict(**entry, kind=c["kind"], precision=tag)
        require(
            set(q["trials"]) == (set() if c.get("unavailable") else set(RADII)), "incomplete run"
        )
    totals = summary(records)
    require(
        all("external" in r and "price_check" in r for r in records.values()),
        "joint audit not present",
    )
    numeric = dict(
        decks=sum(r["external"]["decks"] for r in records.values()),
        points=sum(r["external"]["points"] for r in records.values()),
        worst=max(r["external"]["worst_error"] for r in records.values()),
        grid_evaluations=sum(r["price_check"]["profile_evaluations"] for r in records.values()),
        differences=sum(r["price_check"]["interval_differences"] for r in records.values()),
        prices_compared=sum(r["price_check"]["agrees"] is not None for r in records.values()),
        price_disagreements=sum(r["price_check"]["agrees"] is False for r in records.values()),
    )
    d = dict(
        format="nullbench-trace-transfer/1",
        lock=protocol(),
        episodes=len(records),
        graphs=FAMILIES,
        unavailable=FAMILIES * 3 - len(records) // 2,
        records=digest(records),
        conditions=totals,
        audit=numeric,
    )
    if not checks:
        put_once(root / "summary.json", (canonical(d) + "\n").encode())
    require(d == read(root / "summary.json"), "different graph summary")
    print(canonical(d))
    return d


def run(root, exe, which):
    marker = protocol()
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as d:
        binary = toolchain(Path(d))
        for p, c in cases(STUDY_SEED):
            if which and p["id"] not in which:
                continue
            label = p["id"] + "-" + c["kind"]
            path = root / (label + ".json")
            item = dict(
                lock=marker,
                case=digest([p, c]),
                family=p["id"],
                graph=p["graph"],
                kind=c["kind"],
                tried=c["tried"],
                trials={},
            )
            if path.exists():
                saved = read(path)
                require(
                    {**saved, "trials": {}} == item
                    and set(saved["trials"]) == (set() if c.get("unavailable") else set(RADII)),
                    "stale resumed transfer",
                )
                print("Retained", label, flush=True)
                continue
            if not c.get("unavailable"):
                for tag, radius in RADII.items():
                    record = evaluate(p, c, radius, STUDY_SEED, binary=binary, ngspice=exe)
                    item["trials"][tag] = record
                    print(
                        label,
                        tag,
                        record["first"]["status"],
                        record["first"]["fixed"],
                        record["calls"],
                        record["verified"],
                        record["price_check"]["interval_differences"],
                        flush=True,
                    )
            put_once(path, (canonical(item) + "\n").encode())
    if not which:
        present(root, False)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--ngspice", type=Path)
    p.add_argument("--boards", nargs="+")
    p.add_argument("--summary", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--example", nargs=2, metavar=("BOARD", "KIND"))
    p.add_argument("--precision", choices=list(RADII), default="calibrated")
    a = p.parse_args()
    if a.example:
        protocol()
        choices = [(b, c) for b, c in cases(STUDY_SEED) if [b["id"], c["kind"]] == a.example]
        require(len(choices) == 1 and "net" in choices[0][1], "example unavailable")
        b, c = choices[0]
        print(canonical(issue(b, c["net"], RADII[a.precision], STUDY_SEED)))
    elif a.summary or a.check:
        present(a.out, a.check)
    else:
        require(a.ngspice, "specify a trusted local ngspice path")
        require(
            not a.boards or set(a.boards) <= {f"board{i:02}" for i in range(1, FAMILIES + 1)},
            "unknown board",
        )
        run(a.out, a.ngspice, a.boards)
