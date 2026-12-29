"""Compare exact cover with distinct stand-alone witnesses and weighted greedy."""

from __future__ import annotations

import argparse
from fractions import Fraction
from pathlib import Path

from nullbench.model import read, require, save


def run(out):
    totals = {
        x: 0
        for x in [
            "unshared_us",
            "distinct_us",
            "greedy_us",
            "minimum_us",
            "unshared_n",
            "distinct_n",
            "greedy_n",
            "minimum_n",
        ]
    }
    rows = {}
    for f in sorted((out / "cases").glob("*.json")):
        r = read(f)
        opt = r["selection"]
        targets = {n for n, item in r["builds"].items() if item["status"] == "counterexample"}
        ws = [r["builds"][n]["witness"] for n in targets]
        distinct = {(t["hz"], t["recipe"]): t["cost_us"] for t in ws}
        greedy = []
        while targets:
            candidates = [
                (t, set(t["catches"]) & targets)
                for t in opt["choices"]
                if set(t["catches"]) & targets
            ]
            best, hit = min(
                candidates,
                key=lambda p: (
                    Fraction(p[0]["cost_us"], len(p[1])),
                    -len(p[1]),
                    -p[0]["hz"],
                    p[0]["recipe"],
                ),
            )
            targets -= hit
            greedy.append(best)
        result = dict(
            unshared_us=sum(x["cost_us"] for x in ws),
            distinct_us=sum(distinct.values()),
            greedy_us=sum(x["cost_us"] for x in greedy),
            minimum_us=opt["total_us"],
            unshared_n=len(ws),
            distinct_n=len(distinct),
            greedy_n=len(greedy),
            minimum_n=len(r["suite"]["added"]),
        )
        require(
            result["minimum_us"] <= min(result["distinct_us"], result["greedy_us"]),
            "cover bound violated",
        )
        for k, v in result.items():
            totals[k] += v
        rows[f.stem] = result
    require(len(rows) == 11, "incomplete experiment")
    save(out / "economics.json", {"cases": rows, "totals": totals})
    print(totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("results"))
    run(parser.parse_args().out)
