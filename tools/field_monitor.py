"""Append-only, disarmed follow-up for one two-tone series at a time."""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal
from pathlib import Path
from statistics import median

from nullbench.model import digest, read, require
from tools.field_pair import BASE, GRID, TOLERANCE, Projection, apply_plan
from tools.field_source import publish, sha

VERSION = "nullbench-field-monitor/1"
SIGNALS = ("unit", "visit", "hz", "neg_imag_ohm")
RESULTS = ("unit", "visit", "discharge_id", "capacity_mah")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}")
VALUE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,2})?")
MAX_FILE = 8 * 1024**2


def validate_name(name):
    require(type(name) is str and NAME.fullmatch(name), "use a short unit or discharge code")
    return digest([VERSION, name])


def number(s, scale):
    require(0 < len(s) <= 38 and VALUE.fullmatch(s), "expected a finite decimal value")
    x = Decimal(s)
    require(abs(x) <= 100000, "value out of range")
    return round(x * scale)


def rows(raw, fields):
    require(
        type(raw) is bytes and 0 < len(raw) <= MAX_FILE and b"\0" not in raw,
        "empty or oversized CSV",
    )
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(tuple(next(reader, ())) == fields, "expected " + ",".join(fields))
    identity = None
    for index, row in enumerate(reader, 1):
        require(len(row) == len(fields) and index <= 50000, "bad row width or count")
        key = validate_name(row[0])
        if identity is None:
            identity = key
        require(
            key == identity and re.fullmatch(r"0|[1-9][0-9]{0,7}", row[1]),
            "different unit or malformed visit",
        )
        yield key, int(row[1]), row[2], row[3]


def read_file(path):
    p = Path(path)
    require(
        not p.is_symlink() and p.is_file() and p.stat().st_size <= MAX_FILE, "invalid local file"
    )
    return p.read_bytes()


def trace(raw, model):
    spec = Projection(**model["projection"])
    require(spec.axis == "quadrature", "this reader expects negative imaginary impedance")
    hi, lo = GRID[spec.high], GRID[spec.low]
    points = {}
    unit = None
    for key, n, s, f in rows(raw, SIGNALS):
        unit = key
        freq = number(s, 1000)
        require(freq in (hi, lo) and Decimal(s) * 1000 == freq, "unexpected frequency")
        val = number(f, 1000000000)
        require(abs(val) <= 1000000000, "expected impedance in ohms")
        slot = points.setdefault(n, {})
        require(freq not in slot, "repeated tone")
        slot[freq] = val
    require(
        len(points) >= BASE + 3
        and set(points) == set(range(len(points)))
        and all(len(r) == 2 for r in points.values()),
        "need paired visits numbered consecutively from zero",
    )
    return unit, [(points[n][hi], points[n][lo]) for n in range(len(points))]


def request(model):
    spec = Projection(**model["projection"])
    return dict(
        format=VERSION,
        armed=False,
        mode="read-existing-records",
        instrument="impedance export",
        frequencies_millihz=[GRID[spec.high], GRID[spec.low]],
        quantity="minus imaginary impedance in ohm",
        visits_for_reference=BASE,
        consecutive_alerts=3,
        required_following_discharges=3,
        error_nohm=25000,
        capacity_error_uah=TOLERANCE,
        rule=model,
        signals_csv=list(SIGNALS),
        confirmation_csv=list(RESULTS),
        limitations=[
            "same unit, fixture, operating conditions and post-charge state",
            "three periods per tone is a cost convention",
            "no actuation or safety settings are supplied",
            "silence cannot clear a unit",
            "local identifiers and operator declarations are not authentication",
        ],
    )


def proposal(raw, model):
    unit, signals = trace(raw, model)
    chosen = apply_plan(model, signals)
    at = chosen["at"]
    return dict(
        format=VERSION,
        kind="proposal",
        armed=False,
        input=sha(raw),
        model=digest(model),
        unit=unit,
        state="needs-assay" if at is not None else "no-alert",
        signal=chosen,
        reference=list(range(BASE)),
        follow=list(range(at + 1, at + 4)) if at is not None else [],
    )


def discharges(raw, unit):
    data = {}
    ids = set()
    for key, n, name, value in rows(raw, RESULTS):
        uid = validate_name(name)
        require(
            key == unit and n not in data and uid not in ids, "duplicate discharge or wrong unit"
        )
        ids.add(uid)
        c = number(value, 1000)
        require(0 < c <= 10000000, "expected capacity in mAh")
        data[n] = (uid, c)
    return data


def decision(ref, values):
    require(
        type(ref) is int
        and TOLERANCE < ref <= 10000000
        and len(values) == 3
        and all(type(v) is int and 0 < v <= 10000000 for v in values),
        "invalid capacity block",
    )
    below = [5 * (v + TOLERANCE) < 4 * (ref - TOLERANCE) for v in values]
    above = [5 * (v - TOLERANCE) >= 4 * (ref + TOLERANCE) for v in values]
    return "shortfall" if all(below) else "above" if all(above) else "hold"


def suite(ref, model_id):
    return dict(
        format="nullbench-field-regression/1",
        armed=False,
        scope="same unit and approved conditions",
        reference_uah=ref,
        criterion_pct=80,
        tolerance_uah=TOLERANCE,
        policy=model_id,
        count=3,
        aggregation="all-three",
        otherwise="hold",
        retain_previous=True,
    )


def confirmation(forecast, raw):
    require(forecast["state"] == "needs-assay", "no proposed assay")
    data = discharges(raw, forecast["unit"])
    order = forecast["reference"] + forecast["follow"]
    require(
        set(data) == set(order) and len(order) == 8,
        "supply exactly five baseline and three requested later discharges",
    )
    baseline = [data[j][1] for j in order[:BASE]]
    ref = median(baseline)
    capacity = [data[j][1] for j in order[BASE:]]
    result = decision(ref, capacity)
    return dict(
        format=VERSION,
        kind="assay",
        armed=False,
        input=sha(raw),
        parent=digest(forecast),
        unit=forecast["unit"],
        ids=[data[j][0] for j in order],
        visits=order,
        baseline_uah=baseline,
        values_uah=capacity,
        verdict=result,
        regression=suite(ref, forecast["model"]) if result == "shortfall" else None,
    )


def follow(raw, previous, regression, used):
    unit = previous["unit"]
    data = discharges(raw, unit)
    indices = sorted(data)
    require(
        len(indices) == 3 and indices[0] > previous["visits"][-1] and indices[-1] == indices[0] + 2,
        "three fresh consecutive discharges required",
    )
    ids = [data[i][0] for i in indices]
    require(not used.intersection(ids), "a discharge was already used")
    values = [data[i][1] for i in indices]
    return dict(
        format=VERSION,
        kind="retest",
        armed=False,
        input=sha(raw),
        parent=digest(previous),
        unit=unit,
        visits=indices,
        ids=ids,
        values_uah=values,
        verdict=decision(regression["reference_uah"], values),
        regression=regression,
    )


def path_guard(path):
    p = Path(path)
    require(
        ".." not in p.parts and not any(q.is_symlink() for q in (p, *p.parents)),
        "use a direct local folder",
    )
    return p


def save_entry(folder, n, entry, check):
    target = path_guard(folder) / f"{n:06d}.json"
    require(0 <= n < 1000000, "log full")
    publish(target, dict(content=entry, identity=digest(entry)), check)
    return digest(entry)


def check_forecast(p, model):
    require(
        p["kind"] == "proposal"
        and p["model"] == digest(model)
        and p["reference"] == list(range(BASE)),
        "different rule",
    )
    alert = p["signal"]
    n = alert["at"]
    require(
        type(alert["observations"]) is int and alert["observations"] >= 8, "insufficient history"
    )
    if n is None:
        require(
            p["state"] == "no-alert"
            and not p["follow"]
            and alert["excess"] <= 0
            and not alert["values"],
            "bad quiet record",
        )
    else:
        require(
            type(n) is int
            and n >= 7
            and alert["observations"] == n + 1
            and p["state"] == "needs-assay"
            and p["follow"] == list(range(n + 1, n + 4))
            and len(alert["values"]) == 3
            and min(alert["values"]) - model["threshold"] - model["guard"] == alert["excess"] > 0,
            "invalid alarm",
        )


def log(folder, model):
    path_guard(folder)
    require(folder.is_dir(), "missing evidence folder")
    paths = sorted(folder.glob("*.json"))
    require(paths, "empty history")
    entries = []
    used = set()
    for n, p in enumerate(paths):
        require(
            p.name == f"{n:06d}.json"
            and p.is_file()
            and not p.is_symlink()
            and p.stat().st_size < 65536,
            "missing or foreign step",
        )
        item = read(p)
        require(
            set(item) == {"content", "identity"} and digest(item["content"]) == item["identity"],
            "changed history",
        )
        row = item["content"]
        require(
            row["armed"] is False
            and row["format"] == VERSION
            and all(re.fullmatch("[a-f0-9]{64}", row[k]) for k in ("input", "unit")),
            "invalid history",
        )
        if n == 0:
            check_forecast(row, model)
        else:
            require(
                row["parent"] == digest(entries[-1]) and row["unit"] == entries[0]["unit"],
                "broken history link",
            )
            if n == 1:
                initial = entries[0]
                require(
                    initial["state"] == "needs-assay"
                    and row["kind"] == "assay"
                    and row["visits"] == initial["reference"] + initial["follow"]
                    and len(row["baseline_uah"]) == BASE
                    and all(type(v) is int and 0 < v <= 10000000 for v in row["baseline_uah"]),
                    "bad reference block",
                )
                ref = median(row["baseline_uah"])
                expected = suite(ref, initial["model"]) if row["verdict"] == "shortfall" else None
            else:
                last = entries[-1]["visits"][-1]
                first = row["visits"][0]
                require(
                    row["kind"] == "retest"
                    and first > last
                    and row["visits"] == list(range(first, first + 3))
                    and entries[1]["regression"],
                    "replayed or unqualified regression",
                )
                ref = entries[1]["regression"]["reference_uah"]
                expected = entries[1]["regression"]
            require(
                row["verdict"] == decision(ref, row["values_uah"])
                and digest(row["regression"]) == digest(expected),
                "incorrect decision or changed limit",
            )
            identifiers = set(row["ids"])
            require(
                len(identifiers) == len(row["ids"]) == len(row["visits"])
                and not used.intersection(identifiers)
                and all(re.fullmatch("[a-f0-9]{64}", s) for s in identifiers),
                "reused acquisition",
            )
            used.update(identifiers)
        entries.append(row)
    return entries, used


def submit(action, folder, raw, model, check=False):
    folder = path_guard(Path(folder))
    if action == "predict":
        p = proposal(raw, model)
        if folder.exists():
            require(folder.is_dir(), "expected output folder")
            if any(folder.glob("*.json")):
                log(folder, model)
        n = 0
    else:
        entries, used = log(folder, model)
        if action == "confirm":
            n = 1
            p = confirmation(entries[0], raw)
        else:
            require(
                action == "retest" and len(entries) >= 2 and entries[1]["regression"],
                "no confirmed regression",
            )
            # An unmodified retry reads back the existing entry instead of appending.
            n = next(
                (i for i, e in enumerate(entries) if i >= 2 and e["input"] == sha(raw)),
                len(entries),
            )
            u = {s for row in entries[1:n] for s in row["ids"]}
            p = follow(raw, entries[n - 1], entries[1]["regression"], u)
    identity = save_entry(folder, n, p, check)
    saved, _ = log(folder, model)
    require(digest(saved[n]) == identity, "different persisted decision")
    return p


def example():
    """Short artificial signals for interface testing. No laboratory credit."""
    signals = [",".join(SIGNALS)]
    for j in range(8):
        high = -12000 + j
        low = 1500 + j if j < 5 else 2250 + 4 * j
        signals.extend([f"DEMO,{j},10000,{high / 1e6:.6f}", f"DEMO,{j},31.6,{low / 1e6:.6f}"])

    def capacities(indices, values):
        rows = [",".join(RESULTS)]
        rows.extend(f"DEMO,{j},D{j},{v}" for j, v in zip(indices, values, strict=True))
        return ("\n".join(rows) + "\n").encode()

    return {
        "signal.csv": ("\n".join(signals) + "\n").encode(),
        "assay.csv": capacities(
            [0, 1, 2, 3, 4, 8, 9, 10], [4010, 4000, 3995, 4012, 3990, 3111, 3107, 3078]
        ),
        "repeat.csv": capacities([11, 12, 13], [3099, 3040, 3026]),
    }
