"""Start from one reference SPICE network. Search, refute, strengthen and repeat.

Offline only. The supplied source is parsed as values, never executed as an
ngspice input. A solver, when requested, sees newly generated passive decks.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import os
import re
import sys
import tempfile
from pathlib import Path

from nullbench.emulator import demonstration_profile
from nullbench.forest import Response, atlas
from nullbench.journal import advance, initial, inspect, strengthen
from nullbench.model import (
    Spec,
    Tone,
    canonical,
    decision,
    digest,
    read,
    require,
    spice,
    voltage,
)
from nullbench.netlist import parse
from nullbench.plan import compile_plan
from nullbench.rp import validate
from nullbench.search import cheaper_count, replay
from nullbench.storage import put_once
from tools.campaign import campaign
from tools.census import run_program
from tools.hypotheses import GRAMMAR, propose
from tools.package import safe
from tools.spicecheck import parse_output, run_deck


def save_checked(f, obj, audit):
    if not audit:
        put_once(f, (canonical(obj) + "\n").encode())
    require(
        not f.is_symlink() and digest(read(f)) == digest(obj), "different stored result " + str(f)
    )


def requirements(spec_file, net_file):
    raw = read(spec_file)
    spec = Spec.parse(raw)
    ref = parse(Path(net_file).read_text(encoding="ascii"))
    intro = {"format": "nullbench/1", "spec": raw, "reference": ref, "builds": {"control": ref}}
    base = initial(intro)
    require(replay(intro, base, ref)["verdict"] == "pass", "reference failed original checks")
    intervals = atlas(spec, Response.from_net(ref))["ranges"]
    require(
        all(label == "pass" for series in intervals.values() for _, _, label in series),
        "reference must pass every legal profile and frequency",
    )
    return spec, ref, intro, base


def simulated(data, tests, program):
    responses = {}
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as temp:
        cwd = Path(temp).resolve()
        (cwd / "spinit").touch()
        env = dict(SPICE_SCRIPTS=str(cwd), HOME=str(cwd), LC_ALL="C", PATH=os.defpath)
        for key, net in [("reference", data["reference"]), *data["builds"].items()]:
            deck = spice(net, tests)
            out = run_deck(str(program), cwd, env, deck)
            responses[key] = {"deck": deck, "output": out}
    return responses


def corroborate(spec, data, tests, records):
    """Recheck the old pass and new failure using every stored solver reading."""
    require(set(records) == {"reference", *data["builds"]}, "missing simulator output")
    worst = 0
    for k, net in [("reference", data["reference"]), *data["builds"].items()]:
        row = records[k]
        require(row["deck"] == spice(net, tests), "changed simulation request")
        measured = parse_output(row["output"])
        require(set(measured) == {t.hz for t in tests}, "missing purchased frequency")
        for i, t in enumerate(tests):
            g = measured[t.hz]
            require(math.isfinite(g), "bad AC reading")
            worst = max(worst, abs(g - abs(voltage(net, t.hz))))
            expected = "fail" if k != "reference" and i == len(tests) - 1 else "pass"
            require(
                decision(spec.band(t.hz), g, spec.recipe(t.recipe).guard) == expected,
                "independent outcome differs",
            )
    require(worst < 1e-7, "solver response differs")
    return worst


def check_exports(folder, run_id, head):
    require(re.fullmatch("[a-f0-9]{16}", run_id), "bad run ID")
    home = folder / "runs" / run_id
    require(
        not home.is_symlink() and not (home / "receipt.json").is_symlink(),
        "invalid campaign directory",
    )
    receipt = read(home / "receipt.json")
    require(
        receipt["run"][:16] == run_id
        and receipt["head"] == head
        and receipt["suite_id"] == digest(read(home / "suite.json")),
        "wrong downstream receipt",
    )
    require(
        {"Lab.html", "suite.json", "accepted.plan.json", "decisions.json"} <= set(receipt["files"]),
        "missing campaign products",
    )
    for rel, sha in receipt["files"].items():
        safe(rel)
        file = home / rel
        require(
            file.is_file()
            and not file.is_symlink()
            and file.resolve().is_relative_to(home.resolve())
            and hashlib.sha256(file.read_bytes()).hexdigest() == sha,
            "altered campaign file " + rel,
        )
    return digest(receipt)


def prior_exports(folder, config, existing):
    """Verify all committed downstream receipts before extending any generation."""
    for path in (folder / "reports").glob("[0-9][0-9][0-9].json"):
        require(not path.is_symlink(), "invalid previous result")
        doc = read(path)
        k = doc["completed"]
        require(
            doc["setup"] == digest(config)
            and doc["rounds_requested"] == int(path.stem)
            and type(k) is int
            and 0 <= k <= existing
            and k == len(doc["decisions"]),
            "inconsistent previous request",
        )
        if not k:
            require(doc["stopped"] and doc["run"] is None, "invalid empty search result")
            continue
        collection = {}
        for i, item in enumerate(doc["decisions"], 1):
            stage = read(folder / "history" / f"{i:08}.json")
            finding = read(folder / "rounds" / f"{i:03}.json")
            require(
                item["generation"] == i
                and stage["id"] == item["head"]
                and item["experiment_id"] == digest(finding)
                and stage["targets"] == [item["id"]]
                and item["added"] == stage["suite"]["added"][-1]
                and item["branch"] == finding["search"]["proposal"]["parts"]
                and item["gain"] == round(finding["witness"]["gain"], 10)
                and item["cost_us"] == finding["witness"]["cost_us"]
                and item["prior_tests"] == len(stage["suite"]["legacy"]) + i - 1
                and item["qualifying"] == finding["search"]["counts"]["qualifying"]
                and item["cheaper_excluded"] == finding["cheaper_excluded"],
                "changed campaign decisions",
            )
            collection.update(stage["data"]["builds"])
        combined = read(path.with_name("case-" + path.name))
        require(
            combined == {**stage["data"], "builds": collection}
            and doc["history_head"] == stage["id"]
            and doc["added_us"] == sum(r["cost_us"] for r in doc["decisions"]),
            "changed campaign binding",
        )
        require(
            doc["receipt_id"] == check_exports(folder, doc["run"], stage["id"]), "prior run changed"
        )


def run(spec_file, net_file, folder, rounds=3, exe=None, audit=False):
    spec, ref, base, original = requirements(spec_file, net_file)
    folder = Path(folder)
    require(type(rounds) is int and 1 <= rounds <= 8, "choose one through eight total rounds")
    require(
        not folder.is_symlink() and (not folder.exists() or folder.is_dir()),
        "expected a hunt directory",
    )
    marker = folder / "setup.json"
    for name in ["history", "rounds", "runs", "reports"]:
        require(not (folder / name).is_symlink(), "untrusted output path")
    if not marker.exists():
        require(
            not audit and (not folder.exists() or not any(folder.iterdir())),
            "use a new directory or an existing hunt",
        )
    last = inspect(folder / "history", deep=True)
    existing = last["generation"] if last else 0
    require(existing <= rounds, "a longer history is already installed")
    engine = program = None
    if exe:
        require(not audit, "a saved review never starts a simulator")
        program, engine = run_program(exe)
    elif marker.exists():
        engine = read(marker)["engine"]
    config = dict(
        format="nullbench-hunt/1", reference=ref, spec=base["spec"], grammar=GRAMMAR, engine=engine
    )
    if marker.exists():
        save_checked(marker, config, True)
        prior_exports(folder, config, existing)
    current = original
    head = None
    decisions = []
    collection = {}
    stopped = None
    for i in range(1, rounds + 1):
        selected = propose(spec, ref, current)
        w = selected["proposal"]
        if w is None:
            require(i > existing, "recorded hypothesis disappeared")
            stopped = selected
            break
        name = w["id"]
        candidate = [*ref, *w["parts"]]
        require(name not in collection, "alternative reappeared")
        data = {**base, "builds": {name: candidate}}
        # An eligible observation must precede any change to the ledger.
        require(replay(data, current, candidate)["verdict"] == "pass", "proposal already blocked")
        if i <= existing:
            stored = read(folder / "history" / f"{i:08}.json")
            require(
                stored["parent"] == head and stored["data"] == data and stored["targets"] == [name],
                "a stored round changed",
            )
            expanded = stored["suite"]
        else:
            require(not audit, "missing accepted generation")
            expanded, targets = advance(current, data)
            require(targets == [name], "candidate could not be certified")
        require(
            expanded["added"][:-1] == current["added"] and expanded["legacy"] == current["legacy"],
            "not exactly one extra test",
        )
        plan = compile_plan(data, expanded)
        validate(plan, demonstration_profile(plan), False)
        t = Tone(**expanded["added"][-1])
        tests = [*spec.legacy, *(Tone(**q) for q in expanded["added"])]
        result = replay(data, expanded, candidate)
        require(
            result["verdict"] == "fail" and replay(data, expanded, ref)["verdict"] == "pass",
            "bad regression or control",
        )
        require(
            all(replay(data, expanded, net)["verdict"] == "fail" for net in collection.values()),
            "prior escape lost",
        )
        path = folder / "rounds" / f"{i:03}.json"
        prior_record = read(path) if path.exists() else None
        if i <= existing:
            require(prior_record is not None, "missing original experiment record")
        comparison = None
        if engine:
            if prior_record is not None:
                comparison = prior_record["solver"]
            else:
                require(program is not None, "use the original simulator for additional rounds")
                comparison = simulated(data, tests, program)
            corroborate(spec, data, tests, comparison)
        item = dict(
            format="nullbench-hunt-round/1",
            parent=head,
            case_id=digest(data),
            spec_id=digest(config),
            before=digest(current),
            after=digest(expanded),
            generation=i,
            search=selected,
            witness=result["readings"][-1],
            cheaper_excluded=cheaper_count(spec, t),
            plan_id=plan["id"],
            solver=comparison,
        )
        # A crash here can be resumed using the same pre-checked experiment.
        if not marker.exists():
            save_checked(marker, config, False)
        save_checked(path, item, audit)
        if i <= existing:
            head = stored["id"]
        else:
            journal = strengthen(folder / "history", data, expected=head)
            require(
                journal["suite"] == expanded and journal["changed"],
                "concurrent or incorrect journal change",
            )
            head = journal["head"]
        current = expanded
        collection[name] = candidate
        decisions.append(
            dict(
                generation=i,
                id=name,
                branch=w["parts"],
                qualifying=selected["counts"]["qualifying"],
                prior_tests=len(tests) - 1,
                added=t.to_dict(),
                cost_us=spec.cost(t),
                gain=round(result["readings"][-1]["gain"], 10),
                cheaper_excluded=item["cheaper_excluded"],
                head=head,
                experiment_id=digest(item),
            )
        )
        print(
            "Round",
            i,
            name,
            "prior",
            len(tests) - 1,
            "added",
            t.hz,
            t.recipe,
            spec.cost(t),
            "us",
            file=sys.stderr,
            flush=True,
        )
    if not marker.exists():
        save_checked(marker, config, False)
    report_path = folder / "reports" / f"{rounds:03}.json"
    run_id = receipt = None
    if collection:
        complete = {**base, "builds": collection}
        save_checked(folder / "reports" / f"case-{rounds:03}.json", complete, audit)
        if report_path.exists():
            run_id = read(report_path)["run"]
        else:
            require(not audit, "missing campaign report")
            result = campaign(complete, folder)
            require(
                result["head"] == head
                and result["after"] == {"fail": len(collection)}
                and result["added_this_run"] == 0,
                "extra campaign change",
            )
            run_id = Path(result["lab"]).parent.name
        receipt = check_exports(folder, run_id, head)
    summary = dict(
        format="nullbench-hunt-report/1",
        source="simulation with ngspice" if engine else "analytic model",
        setup=digest(config),
        rounds_requested=rounds,
        completed=len(decisions),
        decisions=decisions,
        history_head=head,
        added_us=sum(x["cost_us"] for x in decisions),
        run=run_id,
        receipt_id=receipt,
        stopped=stopped,
    )
    save_checked(report_path, summary, audit)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument(
        "--rounds", type=int, default=3, help="target total including previously completed rounds"
    )
    p.add_argument(
        "--ngspice", type=Path, help="trusted simulator, required to add rounds to a paired study"
    )
    p.add_argument(
        "--check", action="store_true", help="replay existing evidence without adding to it"
    )
    a = p.parse_args()
    try:
        d = run(a.spec, a.reference, a.folder, a.rounds, a.ngspice, a.check)
        print(
            canonical(
                dict(
                    completed=d["completed"],
                    history_head=d["history_head"],
                    added_us=d["added_us"],
                    lab=str(a.folder / "runs" / d["run"] / "Lab.html") if d["run"] else None,
                    source=d["source"],
                    status="no further proposal in this search"
                    if d["stopped"]
                    else "target reached",
                )
            )
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        ArithmeticError,
    ) as error:
        print(f"Hunt stopped. {error}", file=sys.stderr)
        raise SystemExit(2)
