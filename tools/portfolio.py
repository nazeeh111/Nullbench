"""Find and certify a least-time fixed sequence for an uncertain branch.

Only for the declared passive networks. Writes offline plans and proofs.
"""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from pathlib import Path

from nullbench.journal import initial
from nullbench.model import Tone, canonical, digest, load_case, read, require, spice
from nullbench.search import replay
from nullbench.storage import put_once
from tools.bandwidth import batches
from tools.branch_box import Errors
from tools.hunt import save_checked
from tools.sequence import plan
from tools.variation import freeze

SOURCE = Path("output/redesign")
ROOT = Path("output/sequence")


def encode(d):
    return (canonical(d) + "\n").encode()


def issue(data, key, prior, folder, errors=Errors(), check=False, verbose=False):
    s, ref, nets = load_case(data)
    require(key in nets, "choose a known branch")
    require(not folder.is_symlink() and (not folder.exists() or folder.is_dir()), "invalid folder")
    binding = dict(
        case_id=digest(data), prior_id=digest(prior), variant=key, errors=dict(vars(errors))
    )
    marker = folder / "request.json"
    if folder.exists() and any(folder.iterdir()):
        require(
            marker.is_file() and not marker.is_symlink() and marker.read_bytes() == encode(binding),
            "cannot reuse an unrelated or changed export",
        )
    src = folder / "cover.json"
    require(not src.is_symlink(), "untrusted cover")
    require(not check or src.exists(), "missing cover")
    proof = plan(data, key, prior, errors, read(src) if src.exists() else None, verbose)
    files = {
        "request.json": encode(binding),
        "cover.json": encode(proof),
        "before.json": encode(prior),
        "case.json": encode(data),
    }
    summary = dict(
        family=s.name,
        variant=key,
        proof_id=digest(proof),
        status=proof["status"],
        support=len(proof["support"]),
        regions=proof.get("regions", 0),
        single=proof["single"]["status"],
        one_price=(proof["single"]["witness"] or {}).get("cost_us"),
    )
    if "lower" in proof:
        chosen = proof["lower"]["tests"]
        suite = {**prior, "added": prior["added"] + chosen}
        tests = [Tone(**q) for q in suite["legacy"] + suite["added"]]
        require(len(tests) == len(set(tests)), "repeated setting")
        require(
            replay(data, suite, ref)["verdict"] == "pass"
            and replay(data, suite, nets[key])["verdict"] == "fail",
            "failed to reproduce nominal outcome",
        )
        require(
            sum(s.cost(Tone(**q)) for q in chosen) == proof["lower"]["minimum_us"],
            "wrong sequence charge",
        )
        files["final.suite.json"] = encode(suite)
        for name, doc in batches(data, s, suite, "sequence"):
            files[name] = encode(doc)
        files["reference.cir"] = spice(ref, tests).encode()
        files["candidate.cir"] = spice(nets[key], tests).encode()
        summary.update(
            tests=chosen, cost_us=proof["lower"]["minimum_us"], role="fixed augmented suite"
        )
    else:
        summary["obstruction"] = proof["obstruction"]
    receipt = dict(
        format="nullbench-sequence-receipt/1",
        result=summary,
        sha256={k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
    )
    files["receipt.json"] = encode(receipt)
    if folder.exists():
        for p in folder.iterdir():
            require(
                p.name in files
                and p.is_file()
                and not p.is_symlink()
                and p.read_bytes() == files[p.name],
                "conflicting prior export " + str(p),
            )
    for fname, raw in files.items():
        p = folder / fname
        if not check:
            put_once(p, raw)
        require(p.is_file() and p.read_bytes() == raw, "missing or altered export")
    return summary


def cohort(root=ROOT, check=False, verbose=False):
    records = freeze()["records"]
    out = {}
    totals = Counter()
    for name, item in sorted(records.items()):
        key = item.get("alternative")
        if not key:
            continue
        data = read(SOURCE / name / "case.json")
        prior = read(Path("results/suites") / (name + ".json"))
        r = issue(data, key, prior, root / name, check=check, verbose=verbose)
        out[name] = r
        print(name, r["status"], r.get("tests", []), r.get("cost_us"), r["regions"], flush=True)
        totals[r["status"]] += 1
        totals["tests"] += len(r.get("tests", []))
        totals["total_us"] += r.get("cost_us", 0)
        totals["regions"] += r["regions"]
        totals["support"] += r["support"]
    require(len(out) == 10, "wrong survivor group")
    summary = dict(format="nullbench-portfolios/1", families=out, totals=dict(totals))
    save_checked(root / "summary.json", summary, check)
    print(canonical(dict(totals)))
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", type=Path, nargs="?")
    p.add_argument("--variant")
    p.add_argument("--suite", type=Path)
    p.add_argument("--cohort", action="store_true")
    p.add_argument("--out", type=Path)
    p.add_argument("--check", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--r-pct", type=int, default=5)
    p.add_argument("--l-pct", type=int, default=10)
    p.add_argument("--c-pct", type=int, default=5)
    p.add_argument("--source-hz", type=int, default=1)
    a = p.parse_args()
    try:
        errors = Errors(a.r_pct, a.l_pct, a.c_pct, a.source_hz)
        if a.cohort:
            if a.case or a.suite or a.variant or errors != Errors():
                p.error("cohort uses recorded inputs and tolerances")
            cohort(a.out or ROOT, a.check, a.verbose)
        else:
            if not (a.case and a.out):
                p.error("supply a case and --out or use --cohort")
            data = read(a.case)
            _, _, nets = load_case(data)
            if not a.variant and len(nets) > 1:
                p.error("select one --variant")
            prior = read(a.suite) if a.suite else initial(data)
            r = issue(data, a.variant or next(iter(nets)), prior, a.out, errors, a.check, a.verbose)
            print(canonical(r))
    except (ValueError, TypeError, KeyError, OSError, IndexError, ArithmeticError) as exc:
        p.exit(2, "Stopped. " + str(exc) + "\n")


if __name__ == "__main__":
    main()
