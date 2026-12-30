"""A permanent three-frequency application screen for calibrated complex I/Q data."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, require
from nullbench.storage import put_once
from tools.load_iq import FIRST, LAST, RADIUS, bounds, ceiling, encode, ppm_up
from tools.load_trim import csv_input

PROBE = 1512


def plan():
    body = dict(
        format="nullbench-iq-schedule/1",
        analysis="equal coherent branches",
        mode="offline",
        armed=False,
        reference_ohm=50,
        assumed_ratio_error_ppm=RADIUS,
        max_image_ppm=10_000,
        legacy_mhz=[FIRST, LAST],
        added_mhz=[PROBE],
        ratio="S21/S31",
        trim="complex mean at original endpoints",
        fields=["mhz", "i_real", "i_imag", "q_real", "q_imag"],
        connections=[
            dict(source=i, sink=j, terminations=sorted({1, 2, 3, 4} - {i, j}))
            for i, j in [(1, 2), (2, 1), (1, 3), (3, 1)]
        ],
        require=[
            "offline calibration",
            "50 ohm unused ports",
            "commissioned limits",
            "source off before reconnect",
        ],
    )
    return dict(**body, id=digest(body))


def classify(ratios):
    schedule = plan()
    settings = [*schedule["legacy_mhz"], *schedule["added_mhz"]]
    require(set(settings) <= set(ratios), "supply both old points and the added frequency")
    c = (ratios[FIRST] + ratios[LAST]) / 2
    grades = []
    for h in settings:
        v = ratios[h]
        require((v + c).sq() > 0 and 0.25**2 <= v.sq() <= 4, "weak or singular transfer")
        try:
            lo, hi = bounds(v, c, RADIUS)
            require(hi > 0, "unbounded image")
        except ZeroDivisionError as e:
            raise ValueError("unbounded image") from e
        verdict = "pass" if hi * 10**6 <= 10000 else "fail" if lo * 10**6 > 10000 else "open"
        grades.append(dict(mhz=h, lower_ppm=int(lo * 10**6), upper_ppm=ppm_up(hi), verdict=verdict))
    old = all(v["verdict"] == "pass" for v in grades[:2])
    floor = max(ceiling(ratios[h], ratios[PROBE], RADIUS) for h in (FIRST, LAST))
    verdict = (
        "fail"
        if any(v["verdict"] == "fail" for v in grades)
        else "pass"
        if all(v["verdict"] == "pass" for v in grades)
        else "open"
    )
    return dict(
        format="nullbench-iq-screen/1",
        schedule=schedule["id"],
        accepted_before=old,
        decision=verdict,
        added_failure=old and grades[-1]["verdict"] == "fail",
        all_fixed_trims_excluded=floor >= 10000,
        unavoidable_ppm=floor,
        tests=grades,
        physical_confirmation=False,
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv", type=Path, nargs="?")
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    result = classify(csv_input(args.csv)) if args.csv else plan()
    data = encode(result)
    if args.out:
        put_once(args.out, data)
    print(data.decode(), end="")
    if args.csv:
        return {"pass": 0, "fail": 1, "open": 2}[result["decision"]]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
