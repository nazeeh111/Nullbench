"""Test fixed, one-loss-tolerant masks on a separate constant-current cohort."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from nullbench.model import digest, read, require
from tools import field_cell as source
from tools.field_endpoint import prior
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha
from tools.field_sparse import Contract, Event, checked_reading, estimate

COHORT = {**{k: (4, 1600, 43) for k in range(29, 33)}, **{k: (2, 1400, 4) for k in range(49, 53)}}


def fingerprint():
    return frozen(
        "external",
        [
            "docs/FIELD-EXTERNAL.md",
            "tools/field_external.py",
            "tools/field_sparse.py",
            "tools/field_portfolio.py",
            "tools/field_endpoint.py",
            "bench/field-cell-lock.json",
            "output/field/cell/portfolio.json",
            "output/field/cell/prune.json",
        ],
    )


def policies():
    table = read(ROOT / "cell/portfolio.json")
    result = {}
    for amp, limit, _ in sorted(set(COHORT.values())):
        g = next(x for x in table["shared"] if x["nominal_a"] == amp and x["limit_mah"] == limit)
        require(
            not set(g["cells"]).intersection(source.series_name(i) for i in COHORT),
            "calibration overlap",
        )
        mask = g["best_subset"]["plan"]
        require(mask["status"] in ("minimum", "bounded"), "no calibration")
        result[amp] = mask["offsets"]
    return result


def decide(trace, spec, center, offsets):
    end = source.screen(trace)
    if (
        not isinstance(end, int)
        or trace.amperes != spec.nominal_a
        or abs(trace.ambient - center) > 2
    ):
        return dict(status="ineligible")
    first = next(i for i in range(1, end) if trace.current[i] > 500000)
    low = next(
        (
            k
            for k in range(end + 1, len(trace.volts))
            if trace.volts[k] + spec.voltage_uv < spec.endpoint_uv
        ),
        None,
    )
    if low is None:
        return dict(status="open")
    try:
        event = Event(trace.time[: low + 1], first, end, trace.volts[low])
        event.validate(spec)
        require(all(500000 <= v <= 4350000 for v in trace.volts[: low + 1]), "bad terminal")
        slots = [end + j for j in offsets if end + j <= low]
        received = {i: trace.current[i] for i in [*range(first, end + 1), *slots]}
        # A single missing reading can change only its own weight.
        erase = max(
            slots,
            key=lambda j: (spec.ceiling - checked_reading(spec, received[j])) * event.weight(j),
            default=None,
        )
        if erase is not None:
            del received[erase]
        bound = estimate(spec, event, received)
    except ValueError:
        return dict(status="ineligible")
    return dict(
        status="flag" if bound < spec.limit else "open",
        upper_uah=bound,
        charged=len(slots),
        erased=erase,
        at=low,
        ms=trace.time[low],
    )


def discover(blob, n, offsets):
    unit = source.series_name(n)
    amp, limit, center = COHORT[n]
    spec = Contract(limit, amp)
    rows = [trace for trace, _, _ in source.records(blob, n)]
    calls = []
    for i in range(0, len(rows) - 2, 3):
        trace = rows[i]
        calls.append(
            dict(
                sequence=trace.sequence,
                signature=trace.signature,
                **decide(trace, spec, center, offsets),
            )
        )
    return dict(
        cell=unit,
        rows=len(rows),
        nominal_a=amp,
        limit_mah=limit,
        center_c=center,
        source=sha(blob),
        calls=calls,
    )


def verify(blob, n, offsets, commit):
    require(digest(discover(blob, n, offsets)) == digest(commit), "proposal changed")
    unit = source.series_name(n)
    amp, limit, center = COHORT[n]
    spec = Contract(limit, amp)
    data = list(source.records(blob, n))
    endpoints = prior(blob, unit)
    rows = []
    used = set()
    for i, claim in enumerate(commit["calls"]):
        group = data[3 * i : 3 * i + 3]
        same = len({t.group for t, _, _ in group}) == 1
        stamps = [v[2] for v in group]
        full = same and stamps[0] < stamps[1] < stamps[2]
        evidence = []
        for trace, raw, _ in group:
            signature = trace.signature
            distinct = signature not in used
            used.add(signature)
            rating = decide(trace, spec, center, offsets)
            verdict = source.point(trace, limit)
            checked = source.readback(trace, raw, verdict, limit)
            endpoint = endpoints[trace.sequence]
            if "at" in rating:
                j = rating["at"]
                opening = next(k for k, x in enumerate(trace.current) if x > 500000)
                full = full and all(
                    x <= spec.ceiling + spec.current_ua for x in trace.current[opening : j + 1]
                )
                slot = source.screen(trace)
                choices = [slot + k for k in offsets if slot + k <= j]
                point = Event(trace.time[: j + 1], opening, slot, trace.volts[j])
                # Independent enumeration of every possible deletion.
                observed = {x: trace.current[x] for x in (*range(opening, slot + 1), *choices)}
                currents = {z: checked_reading(spec, y) for z, y in observed.items()}
                clock = point.time
                area = 2 * clock[opening] * spec.ceiling + sum(
                    (currents.get(s, spec.ceiling) + currents.get(s - 1, spec.ceiling))
                    * (clock[s] - clock[s - 1])
                    for s in range(opening + 1, j + 1)
                )
                high = spec.upper(area)
                for x in choices:
                    replaced = (spec.ceiling - currents[x]) * (clock[min(j, x + 1)] - clock[x - 1])
                    high = max(high, spec.upper(area + replaced))
                require(high == rating["upper_uah"], "unexpected deletion")
            full = (
                full
                and distinct
                and trace.amperes == amp
                and abs(trace.ambient - center) <= 2
                and verdict["verdict"] == "fail"
                and checked["agrees"]
            )
            evidence.append(
                dict(
                    sequence=trace.sequence,
                    ambient_c=trace.ambient,
                    signature=signature,
                    mask=rating,
                    battery=verdict["verdict"],
                    agrees=checked["agrees"],
                    charge_pair=bool(endpoint and endpoint["pair"]),
                )
            )
        require(
            evidence[0]["signature"] == claim["signature"]
            and evidence[0]["mask"]["status"] == claim["status"],
            "changed first hypothesis",
        )
        match = full and all(r["mask"]["status"] == "flag" for r in evidence)
        rows.append(
            dict(
                first=claim["sequence"],
                full=bool(full),
                confirmed=bool(match),
                endpoint_supported=bool(match and all(r["charge_pair"] for r in evidence)),
                evidence=evidence,
            )
        )
    return dict(cell=unit, blocks=rows)


def summary(d, v):
    totals = Counter()
    for start, end in zip(d, v, strict=True):
        totals["cells"] += 1
        totals["discharges"] += start["rows"]
        totals["tail"] += start["rows"] % 3
        totals["confirmed_cells"] += any(r["confirmed"] for r in end["blocks"])
        totals["endpoint_cells"] += any(r["endpoint_supported"] for r in end["blocks"])
        for a, b in zip(start["calls"], end["blocks"], strict=True):
            totals["blocks"] += 1
            totals[a["status"]] += 1
            totals["full"] += b["full"]
            totals["confirmed"] += b["confirmed"]
            totals["missed"] += b["full"] and not b["confirmed"]
            totals["unconfirmed"] += a["status"] == "flag" and not b["confirmed"]
            totals["endpoint"] += b["endpoint_supported"]
    return dict(totals)


def run(folder, path, stage, check):
    lock(source.fingerprint(), "cell")
    key = lock(fingerprint(), "external")
    a = Archive("nasa", path)
    masks = policies()
    target = folder / "external/discovery.json"
    members = [source.series_name(n) + ".mat" for n in COHORT]
    if stage == "discover":
        table = [
            discover(raw, n, masks[COHORT[n][0]])
            for n, (_, raw) in zip(COHORT, a.stream(members), strict=True)
        ]
        d = dict(format="nullbench-field-external/1", lock=key, cases=table)
    else:
        before = read(target)
        require(before["lock"] == key, "different lock")
        results = [
            verify(raw, n, masks[COHORT[n][0]], item)
            for n, (_, raw), item in zip(COHORT, a.stream(members), before["cases"], strict=True)
        ]
        target = folder / "external/verification.json"
        d = dict(
            format="nullbench-field-external-check/1",
            lock=key,
            discovery=digest(before),
            results=results,
            totals=summary(before["cases"], results),
        )
    publish(target, d, check)
    print(stage, digest(d), d.get("totals"), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--from-dir", type=Path)
    group.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    opts = p.parse_args()
    run(opts.root, opts.from_dir, opts.stage, opts.check)


if __name__ == "__main__":
    main()
