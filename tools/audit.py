"""Independent coverage, suite cost, control and full-grid verification."""

from __future__ import annotations

import argparse
import math
import subprocess
import tempfile
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from nullbench.design import synthesize
from nullbench.model import digest, read, require, save


def sweep(binary, data):
    s = data["spec"]
    chunks = []
    for name, net in {"reference": data["reference"], **data["builds"]}.items():
        chunks.append(f"{name} {len(net)} {len(s['bands'])} {len(s['recipes'])}")
        chunks += [" ".join(map(str, p)) for p in net]
        chunks += [f"{b['lo']} {b['hi']} {b['minimum']} {b['maximum']}" for b in s["bands"]]
        chunks.append(" ".join(str(r["guard"]) for r in s["recipes"]))
    r = subprocess.run(
        [binary],
        input="\n".join(chunks) + "\n",
        text=True,
        capture_output=True,
        timeout=300,
        check=True,
    )
    out = defaultdict(lambda: defaultdict(list))
    for row in r.stdout.splitlines():
        name, index, lo, hi, v = row.split()
        recipe = s["recipes"][int(index)]["name"]
        out[name][recipe].append(
            [int(lo), int(hi), {"P": "pass", "U": "uncertain", "F": "fail"}[v]]
        )
    require(set(out) == set(data["builds"]) | {"reference"}, "truncated sweep")
    return out


def price(s, hz, recipe):
    r = next(r for r in s["recipes"] if r["name"] == recipe)
    d = next(2**i for i in range(17) if 2**i * hz * 16384 >= 1500000000)
    return (
        s["fixed_us"]
        + math.ceil(Fraction(s["settle_cycles"] * 1000000, hz))
        + r["records"] * (s["transfer_us"] + math.ceil(Fraction(32768 * d, 125)))
    )


def at(table, t):
    return next(v for a, b, v in table[t["recipe"]] if a <= t["hz"] <= b)


def min_cost(target, groups):
    # Dual viewpoint to production search. Incremental Pareto frontier of
    # attainable unions, factored into independent connected components.
    import functools

    blocks = []
    for group in groups:
        linked = [b for b in blocks if b & group]
        blocks = [b for b in blocks if b not in linked]
        blocks.append(functools.reduce(int.__or__, linked, group))
    cost = 0
    for cluster in blocks:
        opts = [(mask, val) for mask, val in groups.items() if mask & cluster]
        opts = [
            (m, v) for m, v in opts if not any(m != n and m | n == n and w <= v for n, w in opts)
        ]
        opts.sort(key=lambda x: x[1])
        # Forced column reductions keep large interval-cover examples small.
        full = cluster
        while full:
            forced = None
            for i in range(full.bit_length()):
                if full >> i & 1:
                    choices = [(m, v) for m, v in opts if m >> i & 1]
                    require(choices, "uncovered failure")
                    if len(choices) == 1:
                        forced = choices[0]
                        break
            if not forced:
                break
            full &= ~forced[0]
            cost += forced[1]
        dp = {0: 0}
        for m, v in opts:
            if not m & full:
                continue
            for covered, c in list(dp.items()):
                u = covered | (m & full)
                if u not in dp or c + v < dp[u]:
                    dp[u] = c + v
            require(len(dp) < 1_000_000, "independent cover too large")
        cost += dp[full]
        target &= ~cluster
    require(not target, "missing cover component")
    return cost


def audit_one(binary, data, report, suite):
    s = data["spec"]
    table = sweep(binary, data)
    require(report["input_id"] == digest(data), "input changed")
    require(suite == report["suite"] and suite["legacy"] == s["legacy"], "base altered")
    require(
        suite["binding"] == digest({"spec": s, "reference": data["reference"]}), "bad suite binding"
    )
    require(table["reference"] == report["control"]["ranges"], "independent control discrepancy")
    require(
        all(v == "pass" for rows in table["reference"].values() for _, _, v in rows),
        "control violation",
    )
    require(set(report["builds"]) == set(data["builds"]), "missing build")
    eligible = []
    independent = []
    for name, net in data["builds"].items():
        finding = report["builds"][name]
        statuses = [at(table[name], t) for t in s["legacy"]]
        require(statuses == [v["verdict"] for v in finding["legacy"]], "legacy mismatch")
        require(finding["net_id"] == digest(net), "build changed")
        if all(x == "pass" for x in statuses):
            require(table[name] == finding["proof"]["ranges"], f"range mismatch {name}")
            states = {v for ranges in table[name].values() for _, _, v in ranges}
            expect = (
                "counterexample"
                if "fail" in states
                else "unresolved"
                if "uncertain" in states
                else "conforming_on_grid"
            )
        else:
            expect = "legacy_failure" if "fail" in statuses else "legacy_uncertain"
        require(expect == finding["status"], "wrong eligibility")
        after = statuses + [at(table[name], t) for t in suite["added"]]
        require(
            ("fail" if "fail" in after else "uncertain" if "uncertain" in after else "pass")
            == finding["after"],
            "suite replay",
        )
        if expect == "counterexample":
            eligible.append(name)
            require("fail" in after, "missed design")
            w = finding["witness"]
            best = min(
                (price(s, b, k), -b, k)
                for k, ranges in table[name].items()
                for _, b, v in ranges
                if v == "fail"
            )
            require(best == (w["cost_us"], -w["hz"], w["recipe"]), "nonminimal witness")
            require(at(table[name], w) == "fail", "witness inactive")
            independent.append(best[0])
    groups = {}
    for r in s["recipes"]:
        k = r["name"]
        # Every cheapest union must end at at least one failing run's right edge.
        ends = {b for n in eligible for _, b, v in table[n][k] if v == "fail"}
        for h in ends:
            m = sum(
                (1 << i)
                for i, n in enumerate(eligible)
                if at(table[n], {"hz": h, "recipe": k}) == "fail"
            )
            v = price(s, h, k)
            groups[m] = min(v, groups.get(m, v))
    best = min_cost((1 << len(eligible)) - 1, groups)
    charge = sum(price(s, t["hz"], t["recipe"]) for t in suite["added"])
    require(best == charge == report["selection"]["total_us"], "suite not optimal")
    require(sum(independent) == report["selection"]["standalone_us"], "bad standalone total")
    count = sum(b["hi"] - b["lo"] + 1 for b in s["bands"]) * len(s["recipes"])
    require(report["catalogue_size"] == count, "wrong catalogue size")
    return dict(
        settings_checked=len(table) * count,
        confirmed=len(eligible),
        minimum_us=best,
        ranges_digest=digest(table),
        all_builds=len(table) - 1,
    )


def audit(out):
    results = {}
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as tmp:
        binary = (Path(tmp) / "sweep").resolve()
        subprocess.run(
            [
                "c++",
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-O3",
                "tools/sweep.cpp",
                "-o",
                binary,
            ],
            check=True,
        )
        for f in sorted(Path("bench/specs").glob("*/*.json")):
            name = f.stem
            result = audit_one(
                binary,
                synthesize(read(f)),
                read(out / "cases" / f.name),
                read(out / "suites" / f.name),
            )
            results[name] = result
            print(name, result["confirmed"], result["settings_checked"], flush=True)
    values = {"cases": results}
    for field in ("settings_checked", "confirmed", "minimum_us", "all_builds"):
        values[field] = sum(r[field] for r in results.values())
    save(out / "audit.json", values)
    print("all", values["confirmed"], values["settings_checked"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("results"))
    audit(p.parse_args().out)
