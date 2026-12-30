"""Choose the next impedance measurement from a local CSV, with no device access.

The first four rows set the installed checks. Extra rows are acquisitions in
time order. Supply both the contract's upper limit and absolute guard in ohms,
or request the retrospective research rule explicitly.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from nullbench.model import canonical, digest, number, require
from tools.driver_policy import fit
from tools.inverse import frac
from tools.resonance import suggest
from tools.resonance_trial import MAXIMUM, METHODS, cost
from tools.trace_io import as_csv, parse_csv, read_text

FIELDS = ("hz", "real_ohm", "imag_ohm", "coherence")


def assess(samples, *, maximum=None, guard=None, research=False, method="rational", budget=MAXIMUM):
    require(4 <= len(samples) <= 625, "supply at least the four installed measurements")
    require(
        method in METHODS and type(budget) is int and 1 <= budget <= 64, "bad strategy or budget"
    )
    old = [r["hz"] for r in samples[:4]]
    require(
        old == sorted(old)
        and len(set(old)) == 4
        and all(type(h) is int and 20 <= h <= 640 for h in old),
        "first four readings must be distinct and increasing between 20 and 640 Hz",
    )
    table = {}
    for row in samples:
        require(set(row) == set(FIELDS), "wrong measurement fields")
        h = row["hz"]
        require(
            type(h) is int and old[0] <= h <= old[-1] and h not in table,
            "duplicate or out-of-range frequency",
        )
        table[h] = [
            number(row["real_ohm"], -1e6, 1e6),
            number(row["imag_ohm"], -1e6, 1e6),
            number(row["coherence"], 0, 1),
        ]
    if research:
        require(maximum is None and guard is None, "choose a specified limit or the research rule")
        scale = fit(old, [table[h] for h in old])[0]
        number(scale, 1e-9, 9999.9999)
        top, delta = 3 * frac(scale), frac(scale) / 10
    else:
        top = frac(number(maximum, 1e-9, 1e4))
        delta = frac(number(guard, 1e-12, 1e4))
        require(delta < top, "guard must be smaller than the limit")
        scale = float((top + delta) * 10 / 31)

    def grade(row):
        x, y, q = map(frac, row)
        if q < frac(0.95):
            return "unusable"
        if x * x + y * y > (top + delta) ** 2:
            return "fail"
        return "pass" if x * x + y * y <= (top - delta) ** 2 else "uncertain"

    grades = [grade(row) for row in table.values()]
    spent = sum(cost(h) for h in list(table)[4:])
    out = dict(
        format="nullbench-impedance-next/1",
        readings_id=digest(samples),
        method=method,
        research=research,
        minimum_hz=old[0],
        maximum_hz=old[-1],
        limit_ohm=float(top),
        guard_ohm=float(delta),
        grades=grades,
        additional_us=spent,
        purchases=len(table) - 4,
        budget=budget,
        status=None,
        next_hz=None,
        field_confirmed=False,
    )
    if any(g != "pass" for g in grades[:4]):
        out["status"] = "installed_blocked"
    elif "fail" in grades[4:]:
        candidates = [h for h, g in zip(table, grades, strict=True) if g == "fail"]
        h = min(candidates, key=lambda h: (cost(h), -h))
        out.update(status="observed_failure", repeat_hz=h, repeat_us=cost(h))
    elif len(table) - 4 >= budget or len(table) == old[-1] - old[0] + 1:
        out["status"] = "no_decision"
    else:
        h = suggest(old, table, scale, method)
        require(h is not None and h not in table and old[0] < h < old[-1], "invalid proposal")
        out.update(status="explore", next_hz=h, next_us=cost(h))
    return out


def example():
    from tools.trace_lab import study

    data = study("drivers/purifi/choices")
    item = next(
        v for k, v in sorted(data["proposals"].items()) if v["action"].get("installed") == "pass"
    )
    return [
        dict(zip(FIELDS, [h, *row], strict=True))
        for h, row in zip(item["action"]["sites"], item["old"], strict=True)
    ]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path, nargs="?", help="CSV in acquisition order")
    p.add_argument(
        "--example", action="store_true", help="print four derived pilot estimates as CSV"
    )
    p.add_argument("--method", choices=METHODS, default="rational")
    p.add_argument("--budget", type=int, default=MAXIMUM, help="maximum additional readings")
    p.add_argument(
        "--research", action="store_true", help="use the study's retrospective threshold"
    )
    p.add_argument("--maximum", type=float, help="upper impedance limit, ohms")
    p.add_argument("--guard", type=float, help="absolute uncertainty, ohms")
    p.add_argument("--json", action="store_true", help="emit a machine-readable result")
    a = p.parse_args(argv)
    try:
        if a.example:
            require(not a.path, "choose a file or the example")
            print(as_csv(example(), FIELDS), end="")
            return
        require(a.path, "use --example or supply a CSV")
        require(
            a.research or (a.maximum is not None and a.guard is not None),
            "set --maximum and --guard in ohms, or opt into --research",
        )
        values = parse_csv(read_text(a.path), FIELDS, max_rows=625)
        result = assess(
            values,
            maximum=a.maximum,
            guard=a.guard,
            research=a.research,
            method=a.method,
            budget=a.budget,
        )
    except ImportError:
        p.error("the model fits need NumPy. Use --method gaps for a standard-library search")
    except (ValueError, TypeError, csv.Error, OSError) as exc:
        p.error(str(exc))
    if a.json:
        print(canonical(result))
        return
    if result["status"] == "explore":
        print(
            f"Measure {result['next_hz']} Hz next. Allow {result['next_us'] / 1000:g} ms for twenty periods."
        )
        print("Append one measured row and rerun. The proposed frequency is exploratory.")
    elif result["status"] == "observed_failure":
        print(
            f"Guarded failure at {result['repeat_hz']} Hz. Repeat the four original checks and that frequency."
        )
    elif result["status"] == "installed_blocked":
        print("The original measurements did not all pass. Resolve them before searching.")
    else:
        print("No guarded failure in the available purchases. Compliance remains unproved.")
    print(
        f"Limit {result['limit_ohm']:g} Ω with ±{result['guard_ohm']:g} Ω guard. "
        f"{result['purchases']} purchases, {result['additional_us'] / 1000:g} ms modeled duration."
    )


if __name__ == "__main__":
    main()
