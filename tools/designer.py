"""Attach the complete finite branch experiment to the offline lab."""

from __future__ import annotations

from pathlib import Path

from nullbench.model import canonical, digest, read, require
from nullbench.storage import decision_table
from tools.hypotheses import GRAMMAR, parts
from tools.population import ROOT, inputs, keyset, load_grid
from tools.portproof import network_port
from tools.redesign_lock import ROOT as DESIGN


def confidence(name):
    from nullbench.plan import verify_plan

    src = Path("output/sequence")
    f = src / name
    data = read(f / "case.json")
    ref = data["reference"]
    key, net = next(iter(data["builds"].items()))
    p = read(f / "cover.json")
    q = read(src / "validation" / (name + ".json"))
    item = read(f / "receipt.json")["result"]
    original = read(f / "before.json")
    final = read(f / "final.suite.json")
    plan = read(f / "sequence-part1.plan.json")
    _, tones = verify_plan(plan)
    require(
        p["case_id"] == digest(data)
        and p["alternative"] == key
        and item["proof_id"] == digest(p) == q["source"]
        and p["status"] == "guaranteed"
        and len(q["seed"]["tests"]) == 4
        and len(p["lower"]["tests"]) == 6
        and [x.to_dict() for x in tones]
        == original["legacy"] + original["added"] + item["tests"]
        == final["legacy"] + final["added"],
        "different example or schedule",
    )
    return dict(
        spec=data["spec"],
        spec_text=canonical(data["spec"]),
        control=ref,
        control_text=canonical(ref),
        ports=[[str(n) for n in v] for v in network_port(ref)],
        variant=key,
        parts=net[-3:],
        prior=original,
        seed=q["seed"]["tests"],
        sequence=item["tests"],
        seed_us=q["seed"]["minimum_us"],
        cost_us=item["cost_us"],
        plan=canonical(plan),
        validation=q["detail"],
        support=item["support"],
        regions=item["regions"],
        totals=q["statistics"],
    )


def one(root, data):
    name = data["spec"]["name"]
    folder = root / name
    tally = read(folder / "prices.json")
    numbers = decision_table((folder / "records.json.gz"))
    grid = load_grid(root, data)
    require(
        digest(grid) == tally["grid_id"] and digest(numbers) == tally["records_id"],
        "mixed interactive records",
    )
    order = list(keyset(data))
    boxes = Path("output/variation") / name
    bounds = {}
    if (boxes / "summary.json").exists():
        check = read(boxes / "summary.json")
        bounds = decision_table((boxes / "certificates.json.gz"))
        require(
            digest(bounds) == check["certificates"]
            and len(bounds) == tally["targets"]
            and digest(tally) == check["grid_prices"],
            "wrong branch tolerance table",
        )
    elif (root / "summary.json").exists():
        raise ValueError("finish tolerance menus before assembling the lab")
    recipes = [x["name"] for x in data["spec"]["recipes"]]
    supplements = read(DESIGN / "summary.json")["records"][name]
    focus = supplements.get("alternative")
    panel = []
    for key in order:
        row = numbers[key]
        ranges = grid["rows"][key]
        w = row.get("witness")
        entry = [key, row["status"], []]
        for recipe in recipes:
            entry[2].append(
                [[a, b, 1 if x == "fail" else 0] for a, b, x in ranges[recipe] if x != "pass"]
            )
        if w:
            entry.append(
                [
                    w["hz"],
                    w["recipe"],
                    w["cost_us"],
                    w["gain"],
                    w["cheaper_excluded"],
                    row["forecast"],
                ]
            )
            if bounds:
                r = bounds[key]
                good = r["witness"]
                entry.append(
                    [
                        r["status"],
                        [good["hz"], good["recipe"], good["cost_us"]] if good else None,
                        [[i["lo"], i["hi"], i["recipe"]] for i in r["intervals"]],
                    ]
                )
            if not focus:
                focus = key
        panel.append(entry)
    demo = order.index(focus) if focus else 0
    schedule = Path("output/schedule") / name
    strong = read(schedule / "summary.json")
    combined = read(schedule / "combined.suite.json")
    require(
        digest(combined) == strong["suite_id"]
        and combined["added"][: len(data["old"]["added"])] == data["old"]["added"]
        and strong["prior_id"] == digest(data["old"]),
        "wrong ordered combined tests",
    )
    joint = read(folder / "joint.suite.json")
    require(
        joint["added"][: len(data["old"]["added"])] == data["old"]["added"]
        and digest(joint) == tally["joint"]["suite_id"],
        "installed suite missing",
    )
    return dict(
        spec=data["spec"],
        control=data["reference"],
        # The persistent suite binding distinguishes integral floats from integers.
        spec_text=canonical(data["spec"]),
        control_text=canonical(data["reference"]),
        prior=data["old"],
        retained=data["follow"],
        additional=joint["added"][len(data["old"]["added"]) :],
        joint_us=tally["joint"]["new_us"],
        combined=combined["added"][len(data["old"]["added"]) :],
        combined_us=strong["cost"],
        parts_count=strong["parts"],
        strong=strong["strong"],
        basis=tally["joint"]["basis"],
        ports=[[str(n) for n in v] for v in network_port(data["reference"])],
        skeleton=parts(data["reference"], 10, 0.001, 1e-8, "0"),
        counts=grid["counts"],
        alternatives=panel,
        focus=demo,
    )


def payload(root=ROOT, partial=False, *, allow_pending_scores=False):
    tables = {}
    for d in inputs():
        name = d["spec"]["name"]
        if partial and not (root / name / "prices.json").exists():
            continue
        tables[name] = one(root, d)
    require(
        "ridge" in tables and (partial or len(tables) == 11), "incomplete interactive experiment"
    )
    if not partial:
        p = read(root / "summary.json")["totals"]["targets"]
        evidence = read(root / "ngspice-summary.json")
        require(
            p
            == evidence["totals"]["confirmed"]
            == sum(t["counts"].get("counterexample", 0) for t in tables.values()),
            "incomplete confirmations",
        )
    from tools.branch_contest import ROOT as ARENA
    from tools.width import run as width_summary

    grade = read(ARENA / "summary.json") if (ARENA / "summary.json").exists() else None
    require(partial or allow_pending_scores or grade is not None, "agent results missing")
    return dict(
        choices=GRAMMAR,
        tables=tables,
        variation={k: confidence(k) for k in ("match", "tank")},
        width=dict(
            policy=read("output/width/suite.json"),
            results=width_summary(),
            audit=read("output/width/audit.json"),
        ),
        arena=grade,
    )


def bundle(template, css, js):
    mark = '<symbol id="scope"'
    icon = '<symbol id="branch" viewBox="0 0 20 20"><path d="M1 5h18M10 5v3l-2 2 4 2-2 2v1M6 16h8M8 18h4"/><circle cx="10" cy="5" r="1.5"/></symbol>'
    nav = '<a href="#converter"'
    link = '<a href="#designer" title="Design search" aria-label="Design search"><svg aria-hidden="true"><use href="#branch"/></svg><span>Design</span></a>'
    require(mark in template and nav in template, "navigation changed")
    template = template.replace(mark, icon + "\n" + mark).replace(nav, link + "\n" + nav)
    template = template.replace("<span>Converter</span>", "<span>ADC</span>")
    css += "\n" + Path("studio/designer.css").read_text()
    css += "\n" + Path("studio/tolerance.css").read_text()
    js += "\n" + Path("studio/designer.js").read_text()
    js += "\n" + Path("studio/tolerance.js").read_text()
    js += "\n" + Path("studio/measurements.js").read_text()
    css += "\n" + Path("studio/measurements.css").read_text()
    return template, css, js
