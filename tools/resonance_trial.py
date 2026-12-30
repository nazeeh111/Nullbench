"""Replay an adaptive search on recorded impedance. Keep the full price of misses."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from pathlib import Path

from nullbench.model import canonical, digest, read, require
from tools.driver_data import MEMBERS, Meter, directory, source
from tools.driver_policy import grade, screen, settings
from tools.driver_trial import ROOT as PREVIOUS
from tools.driver_trial import lock as original
from tools.driver_trial import write
from tools.resonance import suggest

METHODS = ("adaptive", "rational", "gaps")
MAXIMUM = 8
ROOT = Path("output/trace/resonance")
LOCK = Path("bench/resonance-lock.json")
FILES = (
    "docs/RESONANCE-PROTOCOL.md",
    "tools/resonance.py",
    "tools/resonance_trial.py",
    "tools/driver_data.py",
    "tools/driver_policy.py",
    "tools/driver_trial.py",
    "output/trace/drivers/summary.json",
)


def fingerprint():
    return dict(
        format="nullbench-resonance-protocol/1",
        initial=original(),
        rules={name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in FILES},
    )


def lock():
    value = read(LOCK)
    require(fingerprint() == value, "the adaptive protocol changed")
    return digest(value)


def original_data(name):
    summary = read(PREVIOUS / "summary.json")["devices"][name]
    choices = read(PREVIOUS / name / "choices.json")
    audit = read(PREVIOUS / name / "validation.json")
    require(
        choices["driver"] == name
        and choices["lock"] == original()
        and digest(choices) == summary["choices"] == audit["choices"]
        and digest(audit) == summary["audit"],
        "original study differs",
    )
    return choices, audit


def eligible(choices):
    return {k: v for k, v in choices["proposals"].items() if v["action"].get("installed") == "pass"}


def cost(hz):
    return (20_000_000 + hz - 1) // hz


def trajectory(choice, measure, method):
    old = choice["action"]["sites"]
    scale = choice["action"]["scale"]
    observed = dict(zip(old, choice["old"], strict=True))
    require(screen(choice["old"], scale) == "pass", "old screen did not pass")
    path = []
    for _ in range(MAXIMUM):
        hz = suggest(list(old), dict(observed), scale, method)
        require(
            type(hz) is int and old[0] <= hz <= old[-1] and hz not in observed, "illegal request"
        )
        result = measure(hz)
        path.append([hz, result])
        observed[hz] = result
        if grade(result, scale) == "fail":
            break
    return path


def select(choices, rows):
    journeys = {}
    for key, choice in eligible(choices).items():
        band, amp = key.rsplit("_", 1)
        old = choice["action"]["sites"]
        meter = Meter(rows[band, amp, "seed0"])
        measurements = {h: meter.measure(h, True) for h in old}
        require(list(measurements.values()) == choice["old"], "different initial recordings")

        def measure(hz, meter=meter, measurements=measurements):
            if hz not in measurements:
                measurements[hz] = meter.measure(hz, True)
            return measurements[hz]

        journeys[key] = {m: trajectory(choice, measure, m) for m in METHODS}
        require(meter.checked == set(measurements), "estimator mismatch")
    return dict(
        format="nullbench-resonance-search/1",
        lock=lock(),
        choices=digest(choices),
        driver=choices["driver"],
        journeys=journeys,
    )


def hits(paths, scale):
    return sorted({path[-1][0] for path in paths.values() if grade(path[-1][1], scale) == "fail"})


def validate(choices, search, rows):
    repeats = {}
    for key, choice in eligible(choices).items():
        probes = hits(search["journeys"][key], choice["action"]["scale"])
        if not probes:
            continue
        old = choice["action"]["sites"]
        band, amp = key.rsplit("_", 1)
        group = {}
        for kind in ("seed1", "sweep"):
            row = rows.get((band, amp, kind))
            if row is None:
                continue
            meter = Meter(row)
            require(settings(row["low"], row["high"]) == old, "changed measurement band")
            group[kind] = dict(
                before=[meter.measure(h, True) for h in old],
                after={str(h): meter.measure(h, True) for h in probes},
            )
        repeats[key] = group
    return dict(format="nullbench-resonance-repeat/1", search=digest(search), repeats=repeats)


def check_observation(x):
    import math

    require(
        type(x) is list
        and len(x) == 3
        and all(type(a) in (int, float) and math.isfinite(a) for a in x)
        and 0 <= x[2] <= 1,
        "invalid impedance observation",
    )


def check(name, search, tested, full):
    choices, audit = original_data(name)
    groups = eligible(choices)
    require(
        search["format"] == "nullbench-resonance-search/1"
        and tested["format"] == "nullbench-resonance-repeat/1"
        and search["driver"] == name
        and search["choices"] == digest(choices)
        and search["lock"] == lock()
        and tested["search"] == digest(search)
        and set(search["journeys"]) == set(groups),
        "wrong study or missing group",
    )
    n = Counter(groups=len(choices["proposals"]), eligible=len(groups))
    counts = {method: Counter() for method in METHODS}
    require(
        set(tested["repeats"])
        == {k for k, v in groups.items() if hits(search["journeys"][k], v["action"]["scale"])},
        "incomplete repeat checks",
    )
    for key, choice in groups.items():
        group = audit["records"][key]["observations"]
        primary = group["seed0"]
        paths = search["journeys"][key]
        require(set(paths) == set(METHODS) and primary["installed"] == "pass", "wrong search group")
        scale = choice["action"]["scale"]
        old = choice["action"]["sites"]
        require(screen(choice["old"], scale) == "pass", "invalid original")
        positive = bool(primary["grid"].get("fail"))
        n["positive" if positive else "no_observed_failure"] += 1
        seen = {int(k): v for k, v in primary["after"].items()}
        probes = hits(paths, scale)
        repeats = tested["repeats"].get(key, {})
        if probes:
            require(set(repeats) == set(group) - {"seed0"}, "incomplete repeats")
            for kind, row in repeats.items():
                require(
                    row["before"] == group[kind]["before"]
                    and set(row["after"]) == set(map(str, probes)),
                    "changed repeat group",
                )
                for h, obs in row["after"].items():
                    check_observation(obs)
                    require(group[kind]["after"].get(h, obs) == obs, "repeat mismatch")
        for method, path in paths.items():
            c = counts[method]
            require(0 < len(path) <= MAXIMUM, "probe cap exceeded")
            if full:
                recorded = dict(path)
                require(
                    trajectory(choice, recorded.__getitem__, method) == path,
                    "different search path",
                )
            bought = set(old)
            for i, (h, obs) in enumerate(path, 1):
                check_observation(obs)
                require(
                    type(h) is int
                    and old[0] <= h <= old[-1]
                    and h not in bought
                    and seen.setdefault(h, obs) == obs,
                    "invalid or inconsistent purchase",
                )
                bought.add(h)
                c["probes"] += 1
                c["cost_us"] += cost(h)
                c["positive_us" if positive else "other_us"] += cost(h)
                outcome = grade(obs, scale)
                c["read_" + outcome] += 1
                if outcome == "fail":
                    require(i == len(path), "did not stop on guarded failure")
            h, obs = path[-1]
            if grade(obs, scale) != "fail":
                require(len(path) == MAXIMUM, "premature stop")
                c["miss" if positive else "no_observed_failure"] += 1
                continue
            c["hits"] += 1
            c["alarm"] += int(not positive)
            require(positive, "hit outside complete primary grid")
            c["at_" + str(len(path))] += 1
            passed = []
            for kind in ("seed1", "sweep"):
                row = repeats.get(kind)
                if row is None:
                    status = "absent"
                elif screen(row["before"], scale) != "pass":
                    status = "original_blocked"
                else:
                    status = grade(row["after"][str(h)], scale)
                c[kind + "_" + status] += 1
                passed.append(status == "fail")
            c["both"] += int(all(passed))
    return dict(
        search=digest(search),
        tested=digest(tested),
        counts=dict(n),
        methods={k: dict(c) for k, c in counts.items()},
    )


def run(name, out, archive=None, download=False, stage=False):
    choices, _ = original_data(name)
    raw = source(name, archive, download)
    require(hashlib.sha256(raw).hexdigest() == choices["member"], "source changed")
    rows = directory(raw)
    dest = out / name / "search.json"
    search = select(choices, rows)
    write(dest, search)
    print(name, "sealed", digest(search), flush=True)
    if stage:
        return
    result = validate(choices, read(dest), rows)
    totals = check(name, search, result, True)
    write(out / name / "repeat.json", result)
    print(
        name,
        canonical(totals["counts"]),
        {m: c.get("hits", 0) for m, c in totals["methods"].items()},
        flush=True,
    )


def aggregate(root=ROOT, write_summary=False, full=False):
    devices = {
        name: check(
            name, read(root / name / "search.json"), read(root / name / "repeat.json"), full
        )
        for name in MEMBERS
    }
    selected = [d for name, d in devices.items() if name != "purifi"]

    def merge(key):
        count = Counter()
        for d in selected:
            count.update(key(d))
        return dict(count)

    transfer = dict(
        counts=merge(lambda d: d["counts"]),
        methods={m: merge(lambda d, m=m: d["methods"][m]) for m in METHODS},
    )
    summary = dict(
        format="nullbench-resonance-trial/1", lock=lock(), devices=devices, transfer=transfer
    )
    if write_summary:
        write(root / "summary.json", summary)
    require(read(root / "summary.json") == summary, "different summary")
    print(canonical(transfer))
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--driver", choices=list(MEMBERS))
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--archive", type=Path)
    p.add_argument("--download", action="store_true")
    p.add_argument("--select", action="store_true", help="save search before opening repeats")
    p.add_argument(
        "--full", action="store_true", help="recompute each proposal from its prefix using NumPy"
    )
    p.add_argument("--write-summary", action="store_true")
    a = p.parse_args()
    lock()
    if a.driver:
        require(not a.write_summary and not a.full, "check aggregate separately")
        run(a.driver, a.out, a.archive, a.download, a.select)
    else:
        require(not (a.select or a.download or a.archive), "specify a measurement")
        aggregate(a.out, a.write_summary, a.full)
