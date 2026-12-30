"""Select an impedance test from four observations, then open independent records."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import math
from collections import Counter
from pathlib import Path

from nullbench.model import canonical, digest, read, require
from nullbench.storage import put_once
from tools.driver_data import MEMBERS, Meter, directory, source
from tools.driver_policy import decision, grade, screen, settings

ROOT = Path("output/trace/drivers")
LOCK = Path("bench/driver-lock.json")
POLICY = [
    "docs/DRIVER-PROTOCOL.md",
    "tools/driver_policy.py",
    "tools/inverse.py",
    "tools/branch_box.py",
    "nullbench/forest.py",
]


def write(path, data):
    put_once(path, (canonical(data) + "\n").encode())
    require(read(path) == data, "output readback differs")


def fingerprint():
    # Bind the numerical methods used by the driver study independently
    # of the analog CLI, which has additional experiments and a UI.
    from tools import next_probe

    functions = [Meter, select, baseline, alternatives, evaluate, success, totals]
    for name in ("challenge", "harder", "exclude_cell", "miss_tests", "envelope"):
        functions.append(getattr(next_probe, name))
    return dict(
        methods={
            f.__name__: hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in functions
        },
        format="nullbench-impedance-protocol/1",
        development=["purifi"],
        transfer=list(MEMBERS)[1:],
        rules={name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in POLICY},
    )


def lock():
    item = read(LOCK)
    require(fingerprint() == item, "conditional policy or archive reader changed")
    return digest(item)


def select(name, raw, rows):
    proposals = {}
    for (band, amp, kind), row in sorted(rows.items()):
        if kind != "seed0":
            continue
        old = settings(row["low"], row["high"])
        meter = Meter(row)
        values = [meter.measure(f, True) for f in old]
        action = decision(old, values)
        proposals[band + "_" + amp] = dict(old=values, action=action)
        require(meter.checked == set(old), "selection used extra checks")
    require(len(proposals) > 0, "no eligible recordings")
    return dict(
        format="nullbench-impedance-choices/1",
        driver=name,
        lock=lock(),
        member=hashlib.sha256(raw).hexdigest(),
        proposals=proposals,
    )


def baseline(hz, old):
    return hz if old[0] <= hz <= old[-1] and hz not in old else None


def alternatives(old, nominal, proposed):
    _, a, b = max((b / a, -a, -b) for a, b in zip(old, old[1:]))
    gap = round(math.sqrt(a * b))
    return dict(inverse=proposed, gap=baseline(gap, old), nominal=baseline(round(nominal), old))


def evaluate(proposals, entries):
    result = {}
    for key, choice in proposals["proposals"].items():
        band, amp = key.rsplit("_", 1)
        action = choice["action"]
        primary = entries[band, amp, "seed0"]
        old = action["sites"]
        scale = action.get("scale")
        if not scale:
            result[key] = dict(primary="invalid", methods={}, observations={})
            continue
        methods = alternatives(old, primary["nominal"], action["hz"])
        points = sorted(set(h for h in methods.values() if h))
        actual = {}
        for kind in ("seed0", "seed1", "sweep"):
            row = entries.get((band, amp, kind))
            if row is None:
                continue
            require(settings(row["low"], row["high"]) == old, "mismatched bandwidth")
            meter = Meter(row)
            old_values = [meter.measure(h, True) for h in old]
            if kind == "seed0":
                require(choice["old"] == old_values, "original estimates changed")
            readings = {str(h): meter.measure(h, True) for h in points}
            full = Counter(grade(meter.measure(h), scale) for h in range(old[0], old[-1] + 1))
            actual[kind] = dict(
                before=old_values,
                after=readings,
                grid=dict(full),
                installed=screen(old_values, scale),
                sums=len(meter.checked),
                repetitions=row["repetitions"],
                rms=round(row["volts"], 6),
            )
        result[key] = dict(
            primary=actual["seed0"]["installed"], methods=methods, observations=actual
        )
    return result


def success(row, h, scale):
    return bool(
        row
        and h is not None
        and row["installed"] == "pass"
        and grade(row["after"][str(h)], scale) == "fail"
    )


def totals(choices, records):
    n = Counter()
    modes = {k: Counter() for k in ("inverse", "gap", "nominal")}
    require(set(records) == set(choices["proposals"]), "incomplete test group")
    for key, rec in records.items():
        plan = choices["proposals"][key]
        action = plan["action"]
        old = action["sites"]
        require(
            decision(old, plan["old"]) == action, "reported test does not follow from original four"
        )
        n["groups"] += 1
        n["original_" + rec["primary"]] += 1
        n[action["status"]] += 1
        if rec["primary"] == "invalid":
            continue
        scale = action["scale"]
        current = rec["observations"]
        require(
            current["seed0"]["before"] == plan["old"]
            and current["seed0"]["installed"] == rec["primary"]
            and rec["methods"]["inverse"] == action["hz"],
            "changed installation or probe",
        )
        for row in current.values():
            require(
                screen(row["before"], scale) == row["installed"]
                and sum(row["grid"].values()) == old[-1] - old[0] + 1
                and row["sums"]
                == len(set(old) | {h for h in rec["methods"].values() if h is not None})
                and set(row["after"]) == {str(h) for h in rec["methods"].values() if h is not None},
                "incomplete or altered observations",
            )
            n["direct_estimates"] += row["sums"]
        if rec["primary"] != "pass":
            continue
        primary = current["seed0"]
        n["positive" if primary["grid"].get("fail") else "no_observed_failure"] += 1
        for policy, h in rec["methods"].items():
            q = modes[policy]
            if h is None:
                q["abstain"] += 1
                continue
            require(baseline(h, old) == h, "illegal follow-up")
            q["proposed"] += 1
            outcome = grade(primary["after"][str(h)], scale)
            q[outcome] += 1
            if policy == "inverse":
                n["minimum"] += int(action.get("minimum", False))
                if action["status"] == "certified" and outcome != "fail":
                    n["unsupported_certificate_on_data"] += 1
            if outcome == "fail":
                require(primary["grid"].get("fail"), "missing failure")
                for second in ("seed1", "sweep"):
                    repeat = current.get(second)
                    if not repeat:
                        q[second + "_absent"] += 1
                    else:
                        q[second + "_evaluated"] += 1
                        q[second + "_confirmed"] += int(success(repeat, h, scale))
                if all(success(current.get(k), h, scale) for k in ("seed1", "sweep")):
                    q["both_confirmed"] += 1
    return dict(counts=dict(n), methods={k: dict(v) for k, v in modes.items()})


def run(name, root, archive=None, download=False, stage=False):
    raw = source(name, archive, download)
    rows = directory(raw)
    proposal = select(name, raw, rows)
    path = root / name
    saved = path / "choices.json"
    published = ROOT / name / "choices.json"
    if published.is_file():
        require(
            proposal["member"] == read(published)["member"], "input changed from original study"
        )
    write(saved, proposal)
    print(name, "sealed choices", digest(proposal), len(proposal["proposals"]), flush=True)
    if stage:
        return
    trials = evaluate(read(saved), rows)
    stats = totals(proposal, trials)
    result = dict(choices=digest(proposal), records=trials, summary=stats)
    write(path / "validation.json", result)
    print(name, canonical(stats), flush=True)


def aggregate(root, write_summary=False):
    groups = {}
    first = {}
    for name in MEMBERS:
        data = read(root / name / "choices.json")
        tested = read(root / name / "validation.json")
        require(
            data["driver"] == name and data["lock"] == lock() and tested["choices"] == digest(data),
            "wrong measurement choice",
        )
        stats = totals(data, tested["records"])
        require(tested["summary"] == stats, "different grades")
        groups[name] = dict(choices=digest(data), audit=digest(tested), **stats)
        if name != "purifi":
            first[name] = stats

    def merge(k):
        return dict(sum((Counter(k(item)) for item in first.values()), Counter()))

    combined = dict(
        counts=merge(lambda x: x["counts"]),
        methods={m: merge(lambda x, m=m: x["methods"][m]) for m in ("inverse", "gap", "nominal")},
    )
    result = dict(
        format="nullbench-impedance-trial/1", lock=lock(), devices=groups, transfer=combined
    )
    if write_summary:
        write(root / "summary.json", result)
    require(read(root / "summary.json") == result, "different transfer totals")
    print(canonical(combined), flush=True)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--driver", choices=list(MEMBERS))
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--write-summary", action="store_true")
    p.add_argument("--archive", type=Path)
    p.add_argument("--download", action="store_true")
    p.add_argument(
        "--select", action="store_true", help="stop before opening withheld measurements"
    )
    a = p.parse_args()
    if a.driver:
        require(not a.write_summary, "aggregate in a separate command")
        run(a.driver, a.out, a.archive, a.download, a.select)
    else:
        require(not (a.select or a.download or a.archive), "specify one driver")
        aggregate(a.out, a.write_summary)
