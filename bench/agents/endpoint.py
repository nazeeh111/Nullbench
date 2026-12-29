"""Minimal independent agent for the public JSON-lines protocol. Standard library only."""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def choose(s):
    bought = {(x["tone"]["hz"], x["tone"]["recipe"]) for x in s["observations"]}
    budget = s["remaining_us"]
    c = s["cost_terms"]
    r = min(s["recipes"], key=lambda x: x["records"])
    for band in reversed(s["bands"]):
        for hz in (band["hi"], band["lo"], (band["hi"] + band["lo"]) // 2):
            d = 1
            while d * 16384 * hz < 12 * 125000000:
                d *= 2
            cost = (
                c["fixed_us"]
                + (c["settle_cycles"] * 1000000 + hz - 1) // hz
                + r["records"] * (c["transfer_us"] + (32768 * d + 124) // 125)
            )
            if (hz, r["name"]) not in bought and cost <= budget:
                return {"hz": hz, "recipe": r["name"]}
    return {"stop": True}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--count", default=12, type=int)
    p.add_argument("--noise", action="store_true")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--active", action="store_true", help="use the active-filter transfer track")
    group.add_argument("--branches", action="store_true", help="use the structural stress test")
    a = p.parse_args()
    root = Path(__file__).resolve().parents[2]
    target = (
        ["tools.active", "arena"]
        if a.active
        else ["tools.branch_contest", "arena"]
        if a.branches
        else ["tools.contest"]
    )
    cmd = [sys.executable, "-m", *target, "--count", str(a.count)]
    if a.noise:
        cmd.append("--noise")
    with subprocess.Popen(
        cmd, cwd=root, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as host:
        done = False
        for line in host.stdout:
            state = json.loads(line)
            if state["format"] == "nullbench-score/1":
                print(json.dumps(state, indent=2))
                done = True
                break
            if state["outcome"] == "open":
                print(json.dumps(choose(state)), file=host.stdin, flush=True)
        host.stdin.close()
        if not done or host.wait(timeout=15):
            raise RuntimeError("incomplete episode stream")


if __name__ == "__main__":
    main()
