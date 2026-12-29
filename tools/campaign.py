"""End-to-end, local acceptance compiler with an immutable per-case handoff."""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from nullbench.app import casefile, export, export_reserve
from nullbench.journal import advance, initial, inspect, strengthen
from nullbench.model import (
    Tone,
    canonical,
    digest,
    load_case,
    observe,
    read,
    require,
    save,
)
from nullbench.plan import compile_plan, verify_plan
from nullbench.reserve import reserve
from nullbench.sandbox import trial
from nullbench.search import analyze, replay
from nullbench.storage import put_once
from tools.studio import assemble, case_payload


def view_data(data, report, suite, analyses):
    s, _, nets = load_case(data)
    view = deepcopy(report)
    view["suite"] = suite
    coverage = []
    for tone in suite["added"]:
        t = Tone(**tone)
        hits = [n for n, net in nets.items() if observe(s, net, t)["verdict"] == "fail"]
        coverage.append({**s.describe(t), "catches": hits, "selected": True})
    view["selection"]["choices"] = coverage
    path = {}
    for n, net in nets.items():
        path[s.name, n] = trial(s, net, "rational")["path"]
        view["builds"][n]["after"] = replay(data, suite, net)["verdict"]
    payload = case_payload(data, view, path, analyses)
    return dict(
        custom=True,
        cases={s.name: payload},
        box={"config": {"build": None}},
        summary={
            "cases": {
                s.name: {
                    "split": "custom",
                    "catalogue": s.size,
                    "counts": dict(Counter(v["status"] for v in report["builds"].values())),
                    "suite_us": sum(t["cost_us"] for t in coverage),
                }
            }
        },
    )


def campaign(data, folder):
    folder = Path(folder)
    history = folder / "history"
    # Verify provenance before planning an extension. Same input and same suite
    # generate exactly the same run key, even after an interrupted final save.
    last = inspect(history, deep=True)
    prior = last["suite"] if last else initial(data)
    s, ref, nets = load_case(data)
    require(
        prior["binding"] == initial(data)["binding"],
        "use another workspace for a different contract",
    )
    report = analyze(data)
    if prior["added"]:
        suite, targets = advance(prior, data)
    else:
        suite = report["suite"]
        targets = sorted(n for n, r in report["builds"].items() if r["status"] == "counterexample")
    analyses = {"reserve": reserve(data, report), "extension": reserve(data, report, prior=suite)}
    run_id = digest(
        {"input": digest(data), "suite": suite, "analysis": digest(analyses), "export_revision": 2}
    )
    dest = folder / "runs" / run_id[:16]
    before = {k: replay(data, prior, v)["verdict"] for k, v in nets.items()}
    after = {k: replay(data, suite, v)["verdict"] for k, v in nets.items()}
    require(all(before[n] == "pass" and after[n] == "fail" for n in targets), "bad extension")
    require(replay(data, suite, ref)["verdict"] == "pass", "control failed")
    Path(".work").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as tmp:
        staged = Path(tmp) / "run"
        export(data, report, staged / "standalone")
        for kind, study in analyses.items():
            export_reserve(data, study, staged / kind)
        plan = compile_plan(data, suite)
        verify_plan(plan)
        save(staged / "accepted.plan.json", plan)
        save(staged / "suite.json", suite)
        save(staged / "decisions.json", after)
        assemble(staged / "Lab.html", custom=view_data(data, report, suite, analyses))
        paths = sorted(p for p in staged.rglob("*") if p.is_file())
        manifest = {
            str(p.relative_to(staged)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
        }
        # Unexpected content or symlinked subdirectories cannot redirect a publish.
        for parent in (folder, folder / "runs", dest):
            require(not parent.is_symlink(), "unsafe campaign path")
        for p in paths:
            rel = p.relative_to(staged)
            for parent in rel.parents:
                require(not (dest / parent).is_symlink(), "unsafe export path")
            check = dest / rel
            require(
                not check.is_symlink()
                and (not check.exists() or check.read_bytes() == p.read_bytes()),
                f"conflicting prior file {rel}",
            )
        if (dest / "receipt.json").exists():
            receipt = read(dest / "receipt.json")
            require(
                receipt["files"] == manifest and receipt["run"] == run_id,
                "prior run contents changed",
            )
        # Inputs and all export bytes have survived the checks. The journal is
        # authoritative across restarts. There is no actuation in this command.
        applied = strengthen(history, data, last["id"] if last else None)
        require(applied["suite"] == suite, "another writer changed the history")
        for p in paths:
            put_once(dest / p.relative_to(staged), p.read_bytes())
        receipt = {
            "format": "nullbench-campaign/1",
            "run": run_id,
            "head": applied["head"],
            "suite_id": digest(suite),
            "files": manifest,
        }
        put_once(dest / "receipt.json", (canonical(receipt) + "\n").encode())
        require(read(dest / "receipt.json") == receipt, "receipt mismatch")
    return {
        "lab": str(dest / "Lab.html"),
        "bounded_settings_available": sum(
            "witness" in v for v in analyses["reserve"]["builds"].values()
        ),
        "optional_extension": str(dest / "extension" / "suite.json"),
        "head": applied["head"],
        "newly_caught": targets,
        "added_this_run": len(suite["added"]) - len(prior["added"]),
        "total_added": len(suite["added"]),
        "after": dict(Counter(after.values())),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case")
    p.add_argument("workspace", type=Path)
    a = p.parse_args()
    try:
        print(canonical(campaign(casefile(a.case), a.workspace)))
    except (OSError, TypeError, ValueError, KeyError) as e:
        print(f"Campaign stopped. {e}", file=sys.stderr)
        raise SystemExit(2)
