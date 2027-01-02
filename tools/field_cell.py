"""Two-stage capacity audit on NASA Ames cells. Decisions use terminal samples only.

Each three-run block reserves the next two full discharges for confirmation.
Operating points, recharge assurance and measurement quality are explicit.
All times, currents, voltages and capacity bounds in the decision kernel are integers.
"""

from __future__ import annotations

import argparse
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_mat import parse
from tools.field_source import ROOT, Archive, frozen, lock, publish, sha

PILOT = 5
GROUPS = [
    ([5, 6, 7, 18], 1400),
    ([33, 34, 36, 38, 39, 40], 1600),
    ([41, 42, 43, 44, 45, 46, 47, 48, 53, 54, 55, 56], 1400),
]
THRESHOLD = {n: threshold for ids, threshold in GROUPS for n in ids}
SKIP = {
    **{k: "no published stop capacity" for k in range(25, 33)},
    **{k: "control software interrupted" for k in range(49, 53)},
}
PER_MAH = 3600 * 10**6
BASE = dict(voltage_uv=5000, current_ua=20000, clock_ppm=500)
STRESS = dict(voltage_uv=15000, current_ua=40000, clock_ppm=2000)
SCHEDULE = dict(
    format="nullbench-field-capacity/1",
    armed=False,
    mode="offline-replay",
    source="NASA Ames",
    study_screen=["documented charge profile", "initial transfer", "30 s loaded response"],
    threshold_source="per-series protocol",
    endpoint_uv=2700000,
    added="first guarded low-voltage sample before required delivered charge",
    require_new_charge=True,
    confirmations=2,
    assumptions=BASE,
)


def fingerprint():
    return frozen(
        "cell",
        [
            "bench/field-nasa.json",
            "tools/field_mat.py",
            "tools/field_cell.py",
            "docs/FIELD-CELL-PROTOCOL.md",
        ],
    )


def series_name(n):
    return f"B{n:04}"


def vector(data, k, scale):
    return tuple(round(v * scale) if math.isfinite(v) else 10**18 for v in data[k].vector())


def charger(data):
    v = vector(data, "Voltage_measured", 1_000_000)
    i = vector(data, "Current_measured", 1_000_000)
    t = vector(data, "Time", 1000)
    return (
        len(v) == len(i) == len(t)
        and len(v) >= 6
        and 600000 <= t[-1] < 100000000
        and max(v) < 4_350_000
        and max(i) <= 3_000_000
        and min(i) >= -6_000_000
        and max(v) >= 4_180_000
        and 4_100_000 <= v[-1] <= 4_300_000
        and abs(i[-1]) <= 60000
        and max(i) >= 1_200_000
    )


@dataclass(frozen=True)
class Trace:
    sequence: int
    ambient: int
    amperes: int
    full: bool
    time: tuple
    volts: tuple
    current: tuple

    @property
    def group(self):
        return self.ambient, self.amperes

    @property
    def signature(self):
        return digest([self.time, self.volts, self.current])


def records(blob, cell):
    cycles = parse(blob, series_name(cell))["cycle"].data
    n = 0
    charged = False
    prior = None
    last_discharge = None
    seen_charges = set()
    for event in cycles:
        kind = event["type"].data.strip()
        if kind == "impedance":
            continue
        require(kind in ("charge", "discharge"), "unknown operation")
        timestamp = tuple(event["time"].vector())
        data = event["data"].one()
        if kind == "charge":
            charge_id = digest(
                [
                    vector(data, k, scale)
                    for k, scale in (
                        ("Time", 1000),
                        ("Current_measured", 1000000),
                        ("Voltage_measured", 1000000),
                    )
                ]
            )
            charged = (
                charger(data)
                and charge_id not in seen_charges
                and (last_discharge is None or timestamp > last_discharge)
            )
            seen_charges.add(charge_id)
            prior = timestamp
            continue
        n += 1
        time = vector(data, "Time", 1000)
        v = vector(data, "Voltage_measured", 1000000)
        i = tuple(-x for x in vector(data, "Current_measured", 1000000))
        require(len(time) == len(v) == len(i), "unpaired readings")
        first = next((x for x in i if x > 500000), 0)
        amp = min((1, 2, 4), key=lambda a: abs(a * 1000000 - first))
        if abs(amp * 1000000 - first) > 140000:
            amp = 0
        ambient = round(event["ambient_temperature"].one())
        item = Trace(n, ambient, amp, bool(charged and prior < timestamp), time, v, i)
        last_discharge = timestamp
        yield item, data, timestamp
        charged = False


def screen(item):
    if not item.full:
        return "charge"
    t, v, i = item.time, item.volts, item.current
    if not (
        item.amperes
        and len(t) >= 5
        and t[0] == 0
        and 4_000_000 <= v[0] <= 4_320_000
        and abs(i[0]) <= 50000
    ):
        return "initial"
    first = next((j for j, x in enumerate(i) if x > 500000), len(i))
    if first == len(i):
        return "initial"
    if first > 8 or t[first] > 65000:
        return "initial"
    threshold = item.amperes * 1000000
    for j in range(first, len(t)):
        if (
            not 0 < t[j] - t[j - 1] <= 45000
            or v[j] < 3_000_000
            or v[j] > 4_330_000
            or abs(i[j] - threshold) > 85000
        ):
            return "pulse"
        if t[j] >= t[first] + 30000:
            return j
    return "pulse"


def point(item, required, guard=BASE):
    """First decisive sample. Charge uncertainty uses a uniform current bias allowance.

    Integrate current in microamps over milliseconds with trapezoids.
    A milliamp-hour equals 3,600,000,000 microamp milliseconds.
    """
    early = screen(item)
    if isinstance(early, str):
        return dict(verdict="hold", reason=early)
    t, v, i = item.time, item.volts, item.current
    area = 0
    start = next(k for k, x in enumerate(i) if x > 500000)
    seen_edge = False
    u = guard["voltage_uv"]
    m = guard["current_ua"]
    d = guard["clock_ppm"]
    for j in range(1, len(t)):
        delta = t[j] - t[j - 1]
        if (
            not 0 < delta <= 45000
            or not 500000 <= v[j] <= 4350000
            or (j >= start and abs(i[j] - item.amperes * 1000000) > 85000)
            or (j < start and abs(i[j]) > 50000)
        ):
            return dict(verdict="open", reason="profile")
        area += (i[j - 1] + i[j]) * delta
        # Include the entire uncertain turn-on interval. The current may
        # step anywhere between the final idle and first loaded sample.
        step = abs(i[start] - i[start - 1]) * (t[start] - t[start - 1]) if j >= start else 0
        width = 2 * m * t[j] + step
        den = 2 * PER_MAH * 1_000_000
        lo = (area - width) * (1000000 - d) // den
        hi = -((-(area + width) * (1000000 + d)) // den)
        if v[j] - u <= 2700000:
            seen_edge = True
        if j < early:
            continue
        verdict = (
            "fail"
            if v[j] + u < 2700000 and hi < required
            else ("pass" if lo >= required and not seen_edge else None)
        )
        if verdict is not None:
            return dict(
                verdict=verdict,
                at_ms=t[j],
                sample=j,
                lower_mah=lo,
                upper_mah=hi,
                terminal_uv=v[j],
                pulse_ms=t[early],
                pulse_uv=v[early],
            )
        if v[j] + u < 2700000:
            return dict(verdict="open", reason="charge-overlap")
    return dict(verdict="open", reason="short")


def readback(item, data, decision, required):
    """Cross-check with the second current channel and the published lab result.

    This is corroboration on the same run. Physical repeats are handled separately.
    """
    if decision["verdict"] not in ("pass", "fail"):
        return dict(agrees=False)
    key = next((k for k in ("Current_load", "Current_charge") if k in data), None)
    if key is None or "Capacity" not in data or len(data["Capacity"].data) != 1:
        return dict(agrees=False, why="absent")
    c = data["Capacity"].one()
    if not math.isfinite(c) or not 0 < c < 4:
        return dict(agrees=False, why="capacity")
    ma = round(c * 1_000_000)
    j = decision["sample"]
    current = data[key].vector()
    t = data["Time"].vector()
    if len(current) != len(t) or not all(math.isfinite(k) for k in current[: j + 1]):
        return dict(agrees=False, why="unpaired")
    # Independent quadrature path using the magnitude at the load.
    estimate = round(
        math.fsum(
            (abs(current[k]) + abs(current[k - 1])) * (t[k] - t[k - 1]) / 2 for k in range(1, j + 1)
        )
        * 1e6
        / 3600
    )
    agrees = abs(estimate - round((decision["lower_mah"] + decision["upper_mah"]) * 500)) <= 45000
    if decision["verdict"] == "fail":
        agrees = agrees and max(estimate, ma) < required * 1000
    else:
        agrees = agrees and ma >= required * 1000
    # A third calculation gives the entire elapsed time to the load at
    # its nominal setpoint plus 5 percent, including its idle interval.
    safe = -(-(decision["at_ms"] * item.amperes * 105 * 1002) // 360000000)
    return dict(agrees=agrees, source_uah=ma, load_uah=estimate, duration_upper_mah=safe)


def groups(blob, cell):
    seen = set()
    profiles = defaultdict(list)
    for trace, data, timestamp in records(blob, cell):
        prior = trace.signature
        # Retain suspicious rows as unusable rather than skipping a scheduled repeat.
        if prior in seen:
            trace = Trace(
                trace.sequence, *trace.group, False, trace.time, trace.volts, trace.current
            )
        seen.add(prior)
        profiles[trace.group].append((trace, data, timestamp))
    return profiles


def commit_search(blob, cell):
    """Only every third run is visible to the discovery decision."""
    required = THRESHOLD[cell]
    lanes = []
    for (temp, amp), rows in sorted(groups(blob, cell).items()):
        calls = []
        for i in range(0, len(rows) - 2, 3):
            anchor = rows[i][0]
            result = point(anchor, required)
            calls.append(dict(sequence=anchor.sequence, signal=anchor.signature, **result))
        lanes.append(dict(ambient_c=temp, nominal_a=amp, cycles=len(rows), anchors=calls))
    return dict(cell=series_name(cell), required_mah=required, source=sha(blob), lanes=lanes)


def adjudicate(blob, cell, search):
    required = THRESHOLD[cell]
    require(digest(commit_search(blob, cell)) == digest(search), "different discovery")
    streams = groups(blob, cell)
    lanes = []
    for lane in search["lanes"]:
        rows = streams[lane["ambient_c"], lane["nominal_a"]]
        blocks = []
        healthy = None
        for k, prediction in enumerate(lane["anchors"]):
            chunk = rows[k * 3 : k * 3 + 3]
            stamps = [x[2] for x in chunk]
            distinct = (
                stamps[0] < stamps[1] < stamps[2] and len({t.signature for t, _, _ in chunk}) == 3
            )
            labels = []
            stress = []
            for trace, data, _ in chunk:
                grade = point(trace, required)
                alternate = point(trace, required, STRESS)
                checked = readback(trace, data, grade, required)
                labels.append(dict(sequence=trace.sequence, verified=checked["agrees"], **grade))
                stress.append(alternate["verdict"])
            statuses = [x["verdict"] for x in labels]
            good = distinct and all(v["verified"] for v in labels)
            validated = good and len(set(statuses)) == 1
            failure = validated and statuses[0] == "fail"
            if validated and statuses[0] == "pass" and healthy is None:
                healthy = labels[0]["sequence"]
            row = dict(
                first=prediction["sequence"],
                repeat=statuses,
                adjudicated=validated,
                baseline=healthy,
                strong=failure and stress == ["fail"] * 3,
            )
            if statuses[0] == "fail":
                row["detail"] = []
                for (trace, data, _), label in zip(chunk, labels):
                    row["detail"].append(
                        dict(
                            **label,
                            signal=trace.signature,
                            check=readback(trace, data, label, required),
                        )
                    )
            blocks.append(row)
        lanes.append(dict(ambient_c=lane["ambient_c"], nominal_a=lane["nominal_a"], blocks=blocks))
    return dict(cell=series_name(cell), discovery=digest(search), lanes=lanes)


def counts(choices, grades):
    totals = Counter()
    cells = []
    for c, g in zip(choices, grades, strict=True):
        require(g["cell"] == c["cell"] and g["discovery"] == digest(c), "run binding mismatch")
        seen = False
        validation = False
        reports = []
        for lane, audit in zip(c["lanes"], g["lanes"], strict=True):
            require(
                lane["ambient_c"] == audit["ambient_c"]
                and lane["nominal_a"] == audit["nominal_a"]
                and lane["cycles"] // 3 == len(audit["blocks"]),
                "wrong discharge count",
            )
            totals["discharges"] += lane["cycles"]
            totals["unpaired_tail"] += lane["cycles"] % 3
            for v, b in zip(lane["anchors"], audit["blocks"], strict=True):
                totals["blocks"] += 1
                require(
                    v["sequence"] == b["first"] and b["repeat"][0] == v["verdict"],
                    "wrong initial result",
                )
                totals[v["verdict"]] += 1
                if b["adjudicated"]:
                    require(
                        len(set(b["repeat"])) == 1 and v["verdict"] in ("pass", "fail"),
                        "invalid repeat",
                    )
                    totals["repeated_" + v["verdict"]] += 1
                if v["verdict"] != "fail":
                    continue
                require(
                    v["upper_mah"] < c["required_mah"] and v["terminal_uv"] < 2695000,
                    "unsupported rejection",
                )
                seen = True
                if not b["adjudicated"]:
                    continue
                validation = True
                reports.append(
                    dict(
                        nominal_a=lane["nominal_a"],
                        ambient_c=lane["ambient_c"],
                        first=v["sequence"],
                        transition=b["baseline"] is not None,
                        stress=b["strong"],
                    )
                )
        totals["cells"] += 1
        totals["flagged_cells"] += seen
        totals["confirmed_cells"] += validation
        totals["transition_cells"] += any(r["transition"] for r in reports)
        totals["stress_cells"] += any(r["stress"] for r in reports)
        if reports:
            cells.append(dict(cell=c["cell"], threshold=c["required_mah"], repeats=reports))
    return dict(totals=dict(totals), cells=cells)


def study(root, path, stage, check=False):
    version = lock(fingerprint(), "cell")
    archive = Archive("nasa", path)
    ids = sorted(set(THRESHOLD) - {PILOT})
    require(
        set(archive.prefix)
        == {series_name(k) + ".mat" for k in [*THRESHOLD, *SKIP]}
        | {n for n in archive.prefix if n.endswith(".txt")},
        "missing source series",
    )
    files = [series_name(k) + ".mat" for k in ids]
    discovery = root / "discovery.json"
    if stage == "discover":
        items = []
        for n, raw in archive.stream(files):
            c = int(n[1:5])
            items.append(commit_search(raw, c))
        document = dict(format="field-cell-discovery/1", lock=version, records=items)
        publish(discovery, document, check)
        print("discovery", digest(document), flush=True)
    else:
        document = read(discovery)
        require(
            document["lock"] == version
            and [q["cell"] for q in document["records"]] == [s[:-4] for s in files],
            "unexpected discovery record",
        )
        outcomes = []
        for (name, blob), selected in zip(archive.stream(files), document["records"], strict=True):
            outcomes.append(adjudicate(blob, int(name[1:5]), selected))
        result = counts(document["records"], outcomes)
        publish(
            root / "verification.json",
            dict(
                format="field-cell-results/1",
                lock=version,
                discovery=digest(document),
                records=outcomes,
                summary=result,
            ),
            check,
        )
        print(result["totals"], flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("discover", "verify"))
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--download", action="store_true")
    g.add_argument("--from-dir", type=Path)
    p.add_argument("--out", type=Path, default=ROOT / "cell")
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    study(a.out, a.from_dir, a.stage, a.check)


if __name__ == "__main__":
    main()
