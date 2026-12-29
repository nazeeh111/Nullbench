"""Price, verify and export permanent upgrades for the complete branch grammar."""

from __future__ import annotations

import argparse
import csv
import gzip
import io
from collections import Counter
from pathlib import Path

from nullbench.design import synthesize
from nullbench.emulator import demonstration_profile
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
from nullbench.plan import compile_plan
from nullbench.rp import validate
from nullbench.search import cheaper_count, replay
from nullbench.storage import decision_table, put_once
from tools.audit import at
from tools.bandwidth import batches
from tools.covering import optimize, verify
from tools.hunt import save_checked
from tools.population import ROOT, classify, fingerprint, inputs, keyset, load_grid
from tools.portproof import network_port, technique


def least(spec, table, response):
    """Monotone endpoint price, then inspect all ties for largest clearance."""
    edges = []
    for profile, series in table.items():
        for lo, hi, state in series:
            if state == "fail":
                edges.append((spec.cost(Tone(hi, profile)), lo, hi, profile))
    price = min(edges)[0]
    options = []
    for amount, lo, hi, recipe in edges:
        if amount != price:
            continue
        allowance = spec.recipe(recipe).guard
        for h in range(hi, lo - 1, -1):
            if spec.cost(Tone(h, recipe)) > price:
                break
            value = response.gain(h)
            clearance = -spec.band(h).margin(value) - allowance
            require(clearance > 0, "candidate margin lost")
            options.append((clearance, h, recipe, value))
    gap, h, name, gain = max(options)
    t = Tone(h, name)
    return dict(
        hz=h,
        recipe=name,
        cost_us=price,
        gain=round(gain, 12),
        clearance=round(gap, 12),
        cheaper_excluded=cheaper_count(spec, t),
        ties=len(options),
    )


def final_grade(ranges, tests):
    labels = {at(ranges, t) for t in tests}
    return "fail" if "fail" in labels else "uncertain" if "uncertain" in labels else "pass"


def book_rows(s, data, grid, port, nets):
    installed = data["old"]
    old = installed["legacy"] + installed["added"]
    candidates = grid["rows"]
    outcomes = {}
    for k, table in sorted(candidates.items()):
        state = classify(old, table)
        item = {"status": state}
        if state == "counterexample":
            extra = nets[k][-3:]
            r = technique(port, extra)
            item["witness"] = least(s, table, r)
            l, c = extra[1][-1], extra[2][-1]
            import math

            center = round(1 / (math.tau * math.sqrt(l * c)))
            q = math.sqrt(l / c) / extra[0][-1]
            item["beyond_q"] = q > 60
            item["outside_center"] = not any(b.lo < center < b.hi for b in s.bands)
            item["path"] = "shunt" if extra[2][2] == "0" else "bridge"
            b = next((b for b in s.bands if b.lo < center < b.hi), None)
            if q <= 60 and b is not None:
                u = min(recipe.guard for recipe in s.recipes)
                g = [r.gain(h) for h in (center - 1, center, center + 1)]
                item["forecast"] = max(b.minimum - max(g), min(g) - b.maximum) - 2 * u > 1e-10
            else:
                item["forecast"] = False
        outcomes[k] = item
    return outcomes


def previous_cases(s, suite):
    source = next(Path("bench/specs").glob("*/" + s.name + ".json"))
    family = synthesize(read(source))
    report = read(Path("results/cases") / source.name)
    moves = Counter()
    for key, net in family["builds"].items():
        old = report["builds"][key]
        status = replay(family, suite, net)["verdict"]
        require(old["after"] != "fail" or status == "fail", "previous failure escaped")
        require(
            old["status"] != "conforming_on_grid" or status == "pass", "existing control rejected"
        )
        moves[old["after"] + " to " + status] += 1
    return dict(moves)


def pathway(data, grid, records, base, folder, check):
    s = Spec.parse(data["spec"])
    rows = grid["rows"]
    previous = data["follow" if base == "retain" else "old"]
    assert_before = previous["legacy"] + previous["added"]
    positives = {k for k, v in records.items() if v["status"] == "counterexample"}
    before = {k for k in positives if final_grade(rows[k], assert_before) == "fail"}
    targets = positives - before
    proof_path = folder / (base + ".cover.json")
    graph = read(proof_path) if check else optimize(s, rows, targets)
    verify(data["spec"], rows, targets, graph)
    addition = graph["tests"]
    suite = {**previous, "added": previous["added"] + addition}
    all_tests = suite["legacy"] + suite["added"]
    require(
        len({(t["hz"], t["recipe"]) for t in all_tests}) == len(all_tests), "duplicate addition"
    )
    outcomes = Counter()
    for k, r in rows.items():
        grade = final_grade(r, all_tests)
        item = records[k]
        require(k not in positives or grade == "fail", "undetected case")
        require(item["status"] != "initial_failure" or grade == "fail", "prior assertion lost")
        require(item["status"] != "conforming_on_grid" or grade == "pass", "grid control changed")
        if k in positives:
            hits = [t for t in suite["added"][len(data["old"]["added"]) :] if at(r, t) == "fail"]
            require(hits, "missing new coverage")
            item[base] = hits[0]
        outcomes[item["status"] + " to " + grade] += 1
    require(all(at(grid["reference"], t) == "pass" for t in all_tests), "reference regression")
    save_checked(proof_path, graph, check)
    save_checked(folder / (base + ".suite.json"), suite, check)
    # The model used for the plan is the reference only. The assertion checks
    # the public interval and never depends on an expected design identifier.
    ref = data["reference"]
    contract = dict(format="nullbench/1", spec=data["spec"], reference=ref, builds={"control": ref})
    saved = {}
    for path, content in batches(contract, s, suite, base):
        saved[path] = digest(content)
        save_checked(folder / path, content, check)
    start = len(data["old"]["added"])
    extra = suite["added"][start:]
    return dict(
        inherited=len(previous["added"]),
        targeted=len(targets),
        inherited_hits=len(before),
        new_tests=len(addition),
        new_us=graph["minimum_us"],
        total_after_original_32=len(extra),
        total_us=sum(s.cost(Tone(**p)) for p in extra),
        basis=len(graph["basis"]),
        minimum_proof_states=len(graph["bounds"]),
        cover_id=digest(graph),
        suite_id=digest(suite),
        outcomes=dict(outcomes),
        prior_catalogue=previous_cases(s, suite),
        parts=saved,
    )


def family(root, data, check=False):
    s = Spec.parse(data["spec"])
    grid = load_grid(root, data)
    nets = keyset(data)
    out = root / s.name
    results = book_rows(s, data, grid, network_port(data["reference"]), nets)
    pos = [item for item in results.values() if "witness" in item]
    phase = read("output/redesign/summary.json")["records"][s.name]
    require(
        sum(x["forecast"] for x in pos) == phase["screened_installed"], "forecast count changed"
    )
    summary = dict(
        family=s.name,
        grid_id=digest(grid),
        targets=len(pos),
        forecast=sum(x["forecast"] for x in pos),
        high_q=sum(x["beyond_q"] for x in pos),
        outside_center=sum(x["outside_center"] for x in pos),
        shunts=sum(x["path"] == "shunt" for x in pos),
        initial_counts=grid["counts"],
    )
    for m in ["joint", "retain"]:
        summary[m] = pathway(data, grid, results, m, out, check)
    require(summary["joint"]["total_us"] <= summary["retain"]["total_us"], "inconsistent upgrades")
    archive = out / "records.json.gz"
    if not check:
        put_once(archive, gzip.compress(canonical(results).encode(), compresslevel=9, mtime=0))
    require(decision_table(archive) == results, "altered witness table")
    summary["records_id"] = digest(results)
    save_checked(out / "prices.json", summary, check)
    print(
        "Closure",
        s.name,
        len(pos),
        [
            (
                name,
                *[
                    summary[name][k]
                    for k in ("basis", "minimum_proof_states", "new_tests", "total_us")
                ],
            )
            for name in ("joint", "retain")
        ],
        flush=True,
    )
    return summary


def merge(root, check=False):
    current = read(root / "grid-summary.json")
    require(current["lock"] == fingerprint(), "changed census")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        [
            "family",
            "id",
            "installed",
            "structure",
            "forecast",
            "minimum_hz",
            "recipe",
            "minimum_us",
            "ties",
            "cheaper_excluded",
            "joint_hz",
            "joint_recipe",
            "retain_hz",
            "retain_recipe",
        ]
    )
    summary = {}
    totals = Counter()
    choices = {k: Counter() for k in ("joint", "retain")}
    for data in inputs():
        name = data["spec"]["name"]
        s = read(root / name / "prices.json")
        details = decision_table((root / name / "records.json.gz"))
        require(
            s["grid_id"] == current["families"][name]["grid_id"]
            and s["records_id"] == digest(details),
            "mixed raw results",
        )
        summary[name] = s
        totals.update(
            {k: s[k] for k in ("targets", "forecast", "high_q", "outside_center", "shunts")}
        )
        for base in choices:
            choices[base].update({k: v for k, v in s[base].items() if type(v) is int})
        for key, row in sorted(details.items()):
            w = row.get("witness", {})
            writer.writerow(
                [
                    name,
                    key,
                    row["status"],
                    row.get("path", ""),
                    row.get("forecast", ""),
                    *[
                        w.get(x, "")
                        for x in ("hz", "recipe", "cost_us", "ties", "cheaper_excluded")
                    ],
                    *[
                        row.get(label, {}).get(field, "")
                        for label in choices
                        for field in ("hz", "recipe")
                    ],
                ]
            )
    totals["all_variants"] = sum(current["totals"].values())
    require(
        totals["targets"] == current["totals"]["counterexample"]
        and choices["joint"]["inherited"] == 32
        and choices["retain"]["inherited"] == 42,
        "wrong installed suites",
    )
    table = out.getvalue()
    target = root / "index.csv"
    if not check:
        put_once(target, table.encode())
    require(target.read_bytes() == table.encode(), "wrong index")
    result = dict(
        format="nullbench-complete-menu/1",
        grid_id=digest(current),
        totals=dict(totals),
        prices={k: dict(v) for k, v in choices.items()},
        families=summary,
    )
    save_checked(root / "summary.json", result, check)
    print(dict(totals), result["prices"], flush=True)
    return result


def handoff(root, name, key, dest):
    byname = {item["spec"]["name"]: item for item in inputs()}
    require(name in byname, "unknown family")
    d = byname[name]
    require(fingerprint() == read(root / "lock.json"), "changed census")
    tally = read(root / name / "prices.json")
    table = decision_table((root / name / "records.json.gz"))
    require(key in table, "unknown case")
    entry = table[key]
    require(digest(table) == tally["records_id"], "wrong census index")
    grid = load_grid(root, d)
    require(
        digest(grid) == tally["grid_id"]
        and entry["status"] == classify(d["old"]["legacy"] + d["old"]["added"], grid["rows"][key])
        and ("witness" in entry) == (entry["status"] == "counterexample"),
        "wrong original outcome",
    )
    net = keyset(d)[key]
    data = dict(format="nullbench/1", spec=d["spec"], reference=d["reference"], builds={key: net})
    s = Spec.parse(d["spec"])
    before = d["old"]
    active = [Tone(**t) for t in before["legacy"] + before["added"]]
    files = {"case.json": data, "before.json": before, "entry.json": entry}
    old = replay(data, before, net)
    if "witness" in entry:
        w = entry["witness"]
        response = technique(network_port(d["reference"]), net[-3:])
        require(w == least(s, grid["rows"][key], response), "incorrect minimum")
        probe = Tone(w["hz"], w["recipe"])
        single = {**before, "added": [*before["added"], probe.to_dict()]}
        require(
            old["verdict"] == "pass" and replay(data, single, net)["verdict"] == "fail",
            "incorrect individual test",
        )
        require(
            s.cost(probe) == w["cost_us"]
            and decision(s.band(w["hz"]), abs(voltage(net, w["hz"])), s.recipe(w["recipe"]).guard)
            == "fail",
            "wrong margin",
        )
        plan = compile_plan(data, single)
        validate(plan, demonstration_profile(plan), False)
        files["individual.plan.json"] = plan
        files["individual.suite.json"] = single
        active.append(probe)
        # Follow-up evidence is optional for a freshly computed grid.
        if root.resolve() == ROOT.resolve() and Path("output/variation/summary.json").is_file():
            from tools.branch_kit import probe as compile_extra
            from tools.variation import ROOT as variation_root

            folder = variation_root / name
            info = read(folder / "summary.json")
            records = decision_table((folder / "certificates.json.gz"))
            require(
                digest(records) == info["certificates"] and info["grid_prices"] == digest(tally),
                "different branch tolerances",
            )
            record = records[key]
            files["tolerance.json"] = record
            if record["witness"]:
                extra, patch = compile_extra(data, key, before, record["witness"])
                files["tolerance.plan.json"] = extra
                files["tolerance.suite.json"] = patch
                # Keep the original two decks unchanged for resumed handoffs.
                robust_tones = [Tone(**q) for q in patch["legacy"] + patch["added"]]
                files["tolerance.settings.json"] = [t.to_dict() for t in robust_tones]
    combined = Path("output/schedule") / name
    if root.resolve() == ROOT.resolve() and (combined / "combined.suite.json").is_file():
        upgrade = read(combined / "combined.suite.json")
        require(
            digest(upgrade) == read(combined / "summary.json")["suite_id"]
            and replay(data, upgrade, d["reference"])["verdict"] == "pass"
            and ("witness" not in entry or replay(data, upgrade, net)["verdict"] == "fail"),
            "bad combined upgrade",
        )
        files["combined.suite.json"] = upgrade
    require(not dest.is_symlink() and (not dest.exists() or dest.is_dir()), "unsafe export folder")
    for mode in ("joint", "retain"):
        prior = d["old" if mode == "joint" else "follow"]
        suite = read(root / name / (mode + ".suite.json"))
        require(
            digest(suite) == tally[mode]["suite_id"]
            and suite["added"][: len(prior["added"])] == prior["added"]
            and replay(data, suite, d["reference"])["verdict"] == "pass"
            and replay(data, suite, net)["verdict"]
            == final_grade(grid["rows"][key], suite["legacy"] + suite["added"]),
            "inconsistent shared upgrade",
        )
        if "witness" in entry:
            require(replay(data, suite, net)["verdict"] == "fail", "shared suite lost its target")
        files[f"{mode}.suite.json"] = suite
    payloads = {
        filename: (canonical(payload) + "\n").encode() for filename, payload in files.items()
    }
    payloads["candidate.cir"] = spice(net, active).encode()
    payloads["reference.cir"] = spice(d["reference"], active).encode()
    if "tolerance.suite.json" in files:
        payloads["tolerance.cir"] = spice(net, robust_tones).encode()
        payloads["tolerance-reference.cir"] = spice(d["reference"], robust_tones).encode()
    # A prior partial export must belong to the same case. Check *every*
    # existing artifact before publishing the first new file.
    if dest.exists():
        for oldfile in dest.iterdir():
            require(
                oldfile.name in payloads
                and not oldfile.is_symlink()
                and oldfile.is_file()
                and oldfile.read_bytes() == payloads[oldfile.name],
                "conflicting case export " + str(oldfile),
            )
    for filename, raw in payloads.items():
        put_once(dest / filename, raw)
    print(canonical(entry))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--family")
    p.add_argument("--case")
    p.add_argument("--extract", type=Path)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    if a.case:
        if not (a.family and a.extract):
            p.error("--case requires --family and --extract")
        handoff(a.out, a.family, a.case, a.extract)
    else:
        require(fingerprint() == read(a.out / "lock.json"), "changed census")
        selected = [d for d in inputs() if not a.family or d["spec"]["name"] == a.family]
        require(selected, "unknown family")
        for data in selected:
            family(a.out, data, a.check)
        if not a.family:
            merge(a.out, a.check)
