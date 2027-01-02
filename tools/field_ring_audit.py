"""Recompute bearing votes and score the frozen predictions against inspection records.

This audit uses rounded summaries without NumPy. Run tools.field_replay rings
to check the waveform calculations and recorded file identities themselves.
"""

from __future__ import annotations

from nullbench.model import canonical, digest, read, require
from tools import field_rings
from tools.field_source import ROOT, Archive, lock

# Lessmeier et al. (2016), tables 4, 5 and 7. See docs/FIELD-RINGS.md.
# Labels are used only after the decisions. Never parse them from a filename.
REFERENCES = {
    "K006": ("healthy", None),
    "KA06": ("engraved", "outer"),
    "KA22": ("pitting", "outer"),
    "KI08": ("engraved", "inner"),
}
DURATIONS = (500, 1000, 2000, 4000)
RECEIPTS = (
    "ace3376e109e7ddf33ea5e8fa0391af67f9b53ae4e24bba6ba5918cc00dfc547",
    "8cdf0eb128f52fd0503c6550f8ce63b7527f9abb8cb848ba793b060de1650e7e",
)


def frequency_matches(measured, order, speed):
    # Order, speed and result were independently rounded. Allow half a unit
    # of each, using a common denominator for the extremes of the product.
    return (2 * order - 1) * (2 * speed - 1) <= (2 * measured + 1) * 2_000_000 and (
        2 * order + 1
    ) * (2 * speed + 1) >= (2 * measured - 1) * 2_000_000


def check_line(line, speed, name):
    powers = line["harmonics_mdb"]
    require(len(powers) == 7 and all(0 <= p <= 42000 for p in powers), name + " spectrum")
    # A zero score can mean the spectral gate withheld the candidate.
    top = sorted(powers)[-4:]
    if line["score_mdb"]:
        require(
            max(powers[:3]) >= 8000
            and top[1] >= 9000
            and abs(sum(top) - 4 * line["score_mdb"]) <= 4,
            name + " harmonic score",
        )
    require(
        frequency_matches(line["hz_milli"], line["order_ppm"], speed),
        name + " inconsistent shaft frequency",
    )


def votes(rows, speed, targets, expected, unit):
    require([(r["race"], r["ms"]) for r in rows] == expected, unit + " trial menu")
    accepted = set()
    for row in rows:
        race, ms = row["race"], row["ms"]
        label = f"{unit} {race} {ms} ms"
        line = row["line"]
        check_line(line, speed, label)
        original = targets[race]["order_ppm"]
        require(
            frequency_matches(row["frequency_millihz"], original, speed),
            label + " changed direct frequency",
        )
        direct = row["direct"]
        n = sum(x >= 6000 for x in direct["lines_mdb"])
        require(len(direct["lines_mdb"]) == 7 and direct["above_6db"] == n, label + " direct count")
        good = n >= 2 and line["score_mdb"] >= 11000 and abs(line["order_ppm"] - original) <= 18000
        require(row["accepted"] is good, label + " vote")
        if good:
            accepted.add((race, ms))
    return accepted


def outcomes(first, follow):
    """Check both endpoints independently. A short success cannot change the primary one."""
    units = set(REFERENCES)
    require(set(first) == set(follow) == units, "incomplete bearing comparison")
    records = [*first.values(), *follow.values()]
    require(len({r["file"] for r in records}) == 8, "duplicate bearing record")
    summary = {}
    for unit, (kind, reference) in REFERENCES.items():
        a, b = first[unit], follow[unit]
        p = a["prediction"]
        scores = p["scores"]
        require(set(scores) == {"outer", "inner"}, unit + " missing surface")
        for line in scores.values():
            check_line(line, a["speed_millihz"], unit)
        targets = [k for k in ("outer", "inner") if scores[k]["score_mdb"] >= 13000]
        grid = [(k, ms) for ms in DURATIONS for k in targets]
        valid = votes(p["menu"], a["speed_millihz"], scores, grid, unit)
        cost = {k: min((ms for r, ms in valid if r == k), default=None) for k in targets}
        require(cost == p["cost"], unit + " missed least eligible duration")
        checks = [(k, 4000) for k in targets]
        checks.extend((k, t) for k, t in cost.items() if t and t < 4000)
        seen = votes(b["trials"], b["speed_millihz"], scores, checks, unit)
        gold = {reference} if reference else set()
        report = dict(damage=kind, surface=reference, prefix_ms=cost)
        for key, selected in (
            ("confirmed", {k for k, ms in seen if ms == 4000}),
            ("compressed", {k for k, ms in seen if ms == cost[k]}),
        ):
            require(b[key] == sorted(selected), unit + " changed " + key + " outcome")
            report[key] = dict(
                correct=sorted(gold & selected),
                missed=sorted(gold - selected),
                unsupported=sorted(selected - gold),
            )
        summary[unit] = report
    return summary


def audit():
    initial, follow = (read(ROOT / "rings" / f"{k}.json") for k in ("discovery", "verification"))
    study = lock(field_rings.fingerprint(), "rings")
    require(
        initial["lock"] == follow["lock"] == study and follow["discovery"] == digest(initial),
        "different bearing proposal",
    )
    a, b = initial["condition"], follow["condition"]
    require((a, b) == ("N15_M07_F10", "N15_M01_F10"), "wrong torque transfer")
    prior, new = Archive("pader"), field_rings.Rings()
    require(
        set(new.prefix) == {f"{c}_{u}_1.mat" for c in (a, b) for u in REFERENCES}
        and len({v["blob"] for v in new.entries.values()}) == 8
        and not set(REFERENCES).intersection(k.split("_")[3] for k in prior.prefix),
        "unexpected or reused bearing units",
    )
    result = outcomes(initial["cases"], follow["cases"])
    require((digest(initial), digest(follow)) == RECEIPTS, "changed bearing receipts")
    return result


if __name__ == "__main__":
    print(canonical(audit()))
