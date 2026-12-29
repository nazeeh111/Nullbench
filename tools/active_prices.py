"""Independent cost audit from full ngspice grids, with no circuit equations.

The checker uses primitive JSON and gzipped text. It neither imports the policy
nor calls the range partitioner, scheduling module or branch-and-bound solver.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import heapq
import json
import math
import zipfile
from pathlib import Path

from nullbench.storage import put_once

ROOT = Path("output/active")
ARCHIVE = Path("output/Nullbench-active-grids.zip")


def need(x, s):
    if not x:
        raise ValueError(s)


def load(p):
    return json.loads(Path(p).read_bytes())


def price(spec, recipe, hz):
    capture = 16384
    clock = 125000000
    factor = 1
    while capture * factor * hz < 12 * clock:
        factor *= 2
    buffer_us = math.ceil(2 * capture * factor * 1e6 / clock)
    settle_us = math.ceil(spec["settle_cycles"] * 1e6 / hz)
    return spec["fixed_us"] + settle_us + recipe["records"] * (spec["transfer_us"] + buffer_us)


def cheaper_path(masks, prices, goal, cap):
    """Uniform-cost forward search. Exclude every state with price below cap."""
    unique = {}
    for m, c in zip(masks, prices, strict=True):
        if m and c < cap:
            unique[m] = min(c, unique.get(m, c))
    # A cheaper superset can replace any appearance of a dominated choice.
    open_set = []
    for m, c in sorted(unique.items(), key=lambda pair: (pair[1], -pair[0].bit_count())):
        if not any((mask | m) == mask for mask, _ in open_set):
            open_set.append((m, c))
    todo = [(0, 0)]
    dist = {0: 0}
    n = 0
    while todo:
        spent, covered = heapq.heappop(todo)
        if spent != dist[covered]:
            continue
        need(covered != goal, "cheaper active suite found")
        n += 1
        for mask, price_us in open_set:
            value = spent + price_us
            if value >= cap:
                break
            after = mask | covered
            if value < dist.get(after, cap):
                dist[after] = value
                heapq.heappush(todo, (value, after))
    return dict(masks_below_cap=len(unique), undominated=len(open_set), lower_price_states=n)


def family(root, name, archive, manifest):
    folder = root / name
    fixture = load(folder / "input.json")
    proof = load(folder / "proof.json")
    suite = load(folder / "suite.json")
    spec = fixture["spec"]
    bands = spec["bands"]
    sequence = [(i, b["minimum"], b["maximum"]) for b in bands for i in range(b["lo"], b["hi"] + 1)]
    probes = [(h, r["name"]) for h, _, _ in sequence for r in spec["recipes"]]
    guard = [r["guard"] for r in spec["recipes"]]
    prices = [price(spec, r, h) for h, _, _ in sequence for r in spec["recipes"]]
    indices = {v: i for i, v in enumerate(probes)}
    legacy = [indices[t["hz"], t["recipe"]] for t in spec["legacy"]]
    selected = [indices[t["hz"], t["recipe"]] for t in suite["added"]]
    cap = sum(prices[i] for i in selected)
    need(
        cap == suite["extra_us"] and suite["legacy"] == spec["legacy"],
        "different cost or original suite",
    )
    masks = [0] * len(probes)
    positive = {}
    for key in ["reference", *sorted(fixture["builds"])]:
        tag = name + "-" + key
        body = gzip.decompress(archive.read("active-grids/" + tag + ".txt.gz"))
        need(hashlib.sha256(body).hexdigest() == manifest[tag]["raw_sha256"], "wrong AC trace")
        status = []
        for (h, a, b), line in zip(sequence, body.splitlines(), strict=True):
            f, x, y = map(float, line.split())
            need(abs(f - h) < 1e-5 and math.isfinite(x) and math.isfinite(y), "bad axis or phasor")
            g = math.hypot(x, y)
            for u in guard:
                status.append(
                    max(a - g, g - b) - u
                    if g + u < a or g - u > b
                    else -1
                    if max(0, g - u) >= a and g + u <= b
                    else 0
                )
        if key == "reference":
            need(max(status) < 0, "reference gap")
            continue
        item = proof["builds"][key]
        legacy_high = max(status[i] for i in legacy)
        worst = max(status)
        outcome = (
            "legacy_failure"
            if legacy_high > 0
            else "legacy_uncertain"
            if legacy_high == 0
            else "counterexample"
            if worst > 0
            else "unresolved"
            if worst == 0
            else "conforming_on_grid"
        )
        need(item["status"] == outcome, "different raw outcome")
        if outcome != "counterexample":
            continue
        bit = 1 << len(positive)
        best = None
        for i, excess in enumerate(status):
            if excess <= 0:
                continue
            masks[i] |= bit
            h, r = probes[i]
            value = (prices[i], -excess, -h, r)
            if best is None or value < best:
                best = value
        cost, negative, low, r = best
        w = item["witness"]
        need(
            (cost, -low, r) == (w["cost_us"], w["hz"], w["recipe"]), "different least-price witness"
        )
        need(
            sum(c < cost for c in prices) == w["cheaper_excluded"]
            and abs(-negative - w["excess"]) < 1e-10,
            "mispriced tie",
        )
        positive[key] = [cost, -low, r]
    target = (1 << len(positive)) - 1
    installed = 0
    for i in selected:
        installed |= masks[i]
    need(installed == target, "missing active case")
    independent = cheaper_path(masks, prices, target, cap)
    return dict(
        confirmed=len(positive),
        choices=len(prices),
        minimum_us=cap,
        selection=positive,
        **independent,
    )


def run(archive_path, root=ROOT, check=False):
    evidence = load(root / "manifest.json")
    results = {}
    with zipfile.ZipFile(archive_path) as pack:
        need(
            json.loads(pack.read("active-grids/manifest.json")) == evidence, "mismatched companion"
        )
        for f in sorted(root.glob("*/input.json")):
            name = f.parent.name
            results[name] = family(root, name, pack, evidence["files"])
            print(name, results[name]["confirmed"], results[name]["minimum_us"], flush=True)
    proof = dict(
        format="nullbench-active-price-audit/1",
        families=results,
        confirmed=sum(x["confirmed"] for x in results.values()),
        price_us=sum(x["minimum_us"] for x in results.values()),
    )
    need(
        len(results) == 5 and proof["confirmed"] == 114 and proof["price_us"] == 1614119,
        "unexpected selection",
    )
    p = root / "price-audit.json"
    if not check:
        put_once(p, (json.dumps(proof, sort_keys=True, indent=2) + "\n").encode())
    need(load(p) == proof, "wrong active price proof")
    return proof


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--archive", type=Path, default=ARCHIVE)
    a.add_argument("--out", type=Path, default=ROOT)
    a.add_argument("--check", action="store_true")
    opts = a.parse_args()
    run(opts.archive, opts.out, opts.check)
