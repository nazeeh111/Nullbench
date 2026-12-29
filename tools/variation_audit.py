"""Independent complex-domain stationary-point check of the tolerance menus."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from nullbench.model import Spec, Tone, canonical, digest, read, require
from nullbench.storage import decision_table, put_once
from tools.audit import price
from tools.hunt import save_checked
from tools.population import inputs, keyset
from tools.variation import ROOT

SOURCE = Path("tools/tolerance.cpp")


def prepare(d, s, keys, nets):
    prior = d["old"]["legacy"] + d["old"]["added"]
    menu = [q.name for q in s.recipes]
    rows = [[len(d["reference"]), len(s.bands), len(s.recipes), len(keys), len(prior)]]
    rows += d["reference"]
    rows.extend([[b.lo, b.hi, b.minimum, b.maximum] for b in s.bands])
    rows.append([q.guard for q in s.recipes])
    rows.extend([[q["hz"], menu.index(q["recipe"])] for q in prior])
    for k in keys:
        R, L, C = nets[k][-3:]
        rows.append([k, int(C[2] == "in"), R[-1], L[-1], C[-1]])
    return "".join(" ".join(map(str, v)) + "\n" for v in rows)


def collect(raw, s, keys):
    entries = {k: dict(corners=[], all=[]) for k in keys}
    for line in raw.splitlines():
        k, a, *args = line.split()
        row = entries[k]
        require("interior" not in row, "extraneous comparison")
        if a == "end":
            prior, n = args
            require(
                prior in ("0", "1") and 0 <= int(n) <= s.size // len(s.recipes), "damaged count"
            )
            row.update(guaranteed_prior=prior == "1", interior=int(n))
            continue
        r, lo, hi, side = args
        require(
            a in ("0", "1")
            and side in ("L", "H")
            and 0 <= int(r) < len(s.recipes)
            and int(lo) <= int(hi)
            and s.band(int(lo)) == s.band(int(hi)),
            "bad interval",
        )
        row["all" if a == "1" else "corners"].append(
            dict(
                lo=int(lo),
                hi=int(hi),
                recipe=s.recipes[int(r)].name,
                side="low" if side == "L" else "high",
            )
        )
    require(all("interior" in e for e in entries.values()), "missing case")
    return entries


def ordering(v):
    return v["recipe"], v["lo"], v["hi"], v["side"]


def within(ranges, test):
    return any(v["recipe"] == test.recipe and v["lo"] <= test.hz <= v["hi"] for v in ranges)


def examine(d, s, rows, observed):
    totals = Counter()
    small = []
    for key, item in rows.items():
        v = observed[key]
        for tag in ("all", "corners"):
            prev = {}
            for z in sorted(v[tag], key=ordering):
                r = z["recipe"]
                require(prev.get(r, 0) < z["lo"], "duplicate interval")
                prev[r] = z["hi"]
        # This is a deliberately weaker numeric necessary condition, testing
        # the three integer offsets. Report any discrepancy instead of passing
        # this off as proof of the intervening continuum.
        require(
            sorted(v["all"], key=ordering) == sorted(item["intervals"], key=ordering),
            "continuous/three-point disagreement "
            + s.name
            + "/"
            + key
            + " "
            + canonical([v["all"], item["intervals"]]),
        )
        require(item["guaranteed_prior"] == v["guaranteed_prior"], "different eligibility " + key)
        totals["cases"] += 1
        totals["profiles"] += s.size
        totals["interior_extrema"] += v["interior"]
        totals["interior_cases"] += int(v["interior"] > 0)
        counts = [sum(q["hi"] - q["lo"] + 1 for q in v[tag]) for tag in ("corners", "all")]
        require(counts[0] >= counts[1], "spurious gain from relaxation")
        totals["false_corner_settings"] += counts[0] - counts[1]
        totals["false_corner_cases"] += int(counts[0] > counts[1])
        totals["lost_single"] += int(counts[1] == 0 and counts[0] > 0)
        if v["corners"]:

            def order(x):
                return price(d["spec"], x.hz, x.recipe), -x.hz, x.recipe

            t = min([Tone(q["hi"], q["recipe"]) for q in v["corners"]], key=order)
            if not within(v["all"], t):
                totals["invalid_lowest"] += 1
                if len(small) < 4:
                    small.append(dict(variant=key, corner_only=t.to_dict(), whole=item["witness"]))
        if v["all"]:
            t = min([Tone(q["hi"], q["recipe"]) for q in v["all"]], key=order)
            got = item["witness"]
            require(order(t) == (got["cost_us"], -got["hz"], got["recipe"]), "stale price")
    return dict(totals), small


def audit(d, root, program=None, check=False):
    s = Spec.parse(d["spec"])
    folder = root / s.name
    rows = decision_table((folder / "certificates.json.gz"))
    require(digest(rows) == read(folder / "summary.json")["certificates"], "wrong certificate file")
    keys = sorted(rows)
    nets = keyset(d)
    content = prepare(d, s, keys, nets)
    target = folder / "numeric.txt.gz"
    if program:
        grouped = []
        for off in range(0, max(1, len(keys)), 64):
            req = prepare(d, s, keys[off : off + 64], nets)
            r = subprocess.run(
                [program], input=req, text=True, capture_output=True, check=True, timeout=480
            )
            require(not r.stderr, "numeric diagnostics " + r.stderr[:180])
            grouped.append(r.stdout)
        raw = "".join(grouped)
    else:
        require(check, "no audit binary supplied")
        raw = gzip.decompress(target.read_bytes()).decode()
    observed = collect(raw, s, keys)
    totals, examples = examine(d, s, rows, observed)
    report = dict(
        format="nullbench-box-audit/1",
        family=s.name,
        totals=totals,
        examples=examples,
        solver=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        input_id=digest(content),
        cases=digest(rows),
        raw_id=digest(raw),
    )
    if not check:
        if not target.exists():
            put_once(target, gzip.compress(raw.encode(), mtime=0))
        require(gzip.decompress(target.read_bytes()).decode() == raw, "different numerical result")
    save_checked(folder / "numeric.json", report, check)
    print(s.name, report["totals"], flush=True)
    return report


def merge(root=ROOT, check=False):
    reports = {}
    totals = Counter()
    for d in inputs():
        name = d["spec"]["name"]
        reports[name] = read(root / name / "numeric.json")
        totals.update(reports[name]["totals"])
    require(
        totals["cases"] == read(root / "summary.json")["totals"]["targets"],
        "missing audit families",
    )
    result = dict(format="nullbench-tolerance-comparison/1", families=reports, totals=dict(totals))
    save_checked(root / "numeric-summary.json", result, check)
    print("Total numeric checks", dict(totals), flush=True)
    return result


def run(root=ROOT, names=None, check=False):
    cases = {d["spec"]["name"]: d for d in inputs()}
    selected = names or list(cases)
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as tmp:
        program = None
        if not check:
            program = (Path(tmp) / "box").resolve()
            subprocess.run(
                ["c++", "-std=c++17", "-O3", str(SOURCE), "-o", str(program)],
                check=True,
                timeout=180,
            )
        for name in selected:
            audit(cases[name], root, program, check)
    if not names:
        return merge(root, check)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--family", nargs="+")
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.out, a.family, a.check)
