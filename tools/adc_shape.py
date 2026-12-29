"""Compare published sine-test DNL with ramp occupancy across converter units.

The offline reader uses sums, sums of squares and cross products. Pass the
author's saved HTML or just the numerical real_dnl listing to reconstruct them.
No HTML, source listing or raw data from the second experiment are distributed.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import re
from decimal import ROUND_HALF_EVEN, Decimal
from html.parser import HTMLParser
from pathlib import Path
from statistics import median

from nullbench.adc import CONTROL, HOLD, TRAIN, read_adc
from nullbench.model import canonical, read, require
from nullbench.storage import put_once

SOURCE = "https://pico-adc.markomo.me/INL-DNL/"
PROOF = Path("output/adc-shape.json")
ADC = Path("bench/archives/adc")
SCALE = 10**9
INTERIOR = range(64, 4032)
FIELDS = ("interior", "without_peaks", "shift_left", "shift_right")


class Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []

    def handle_data(self, text):
        self.text.append(text)


def listing(text):
    if "<" in text and ">" in text:
        html = Visible()
        html.feed(text)
        html.close()
        text = "".join(html.text)
    if "real_dnl" in text:
        # Only read number tokens. No third-party expression is ever evaluated.
        area = text.partition("real_dnl")[2]
        label = '"' * 3
        require(area.count(label) >= 2, "DNL listing missing")
        text = area.partition(label)[2].partition(label)[0]
    rows = [s.strip() for s in text.splitlines() if s.strip()]
    require(
        len(rows) == 4095
        and all(re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", s) for s in rows),
        "expected exactly 4095 published values",
    )
    values = [Decimal(s) for s in rows]
    require(all(abs(x) <= 20 for x in values), "DNL outside expected range")
    return [int((v * SCALE).to_integral_value(rounding=ROUND_HALF_EVEN)) for v in values]


def peaks(data):
    return sorted(sorted(INTERIOR, key=lambda i: (data[i], i))[-4:])


def active(label, excluded):
    shift = {"shift_left": -1, "shift_right": 1}.get(label, 0)
    return [
        i
        for i in INTERIOR
        if i + shift in INTERIOR
        and (label == "interior" or (i not in excluded and i + shift not in excluded))
    ], shift


def coefficient(n, x, xx, y, yy, xy):
    a = n * xx - x * x
    b = n * yy - y * y
    cross = n * xy - x * y
    require(a > 0 and b > 0 and cross**2 <= a * b, "invalid scalar products")
    return round(cross / math.sqrt(a * b), 7)


def groups(x, scale, offset):
    return [
        round(median(x[i] for i in INTERIOR if (i + 1) & (-1 - i) == 1 << k) / scale - offset, 6)
        for k in range(12)
    ]


def reduce_rows(data, ramps):
    primary = peaks(data)
    totals = {}
    for label in FIELDS:
        idx, offset = active(label, set(primary))
        totals[label] = dict(
            count=len(idx),
            sum=str(sum(data[i] for i in idx)),
            squares=str(sum(data[i] ** 2 for i in idx)),
            products={
                k: str(sum(data[i] * h[i + offset] for i in idx)) for k, h in sorted(ramps.items())
            },
        )
    return dict(
        source=SOURCE,
        statistic="sine histogram DNL in 1e-9 LSB units",
        length=len(data),
        integer_sha256=hashlib.sha256(
            ("".join(str(v) + "\n" for v in data)).encode("ascii")
        ).hexdigest(),
        peaks=[dict(code=i, dnl=round(data[i] / SCALE, 6)) for i in primary],
        totals=totals,
        medians=groups(data, SCALE, 0),
    )


def evaluate(sine, ramps):
    excluded = {p["code"] for p in sine["peaks"]}
    require(
        sine["source"] == SOURCE
        and sine["length"] == 4095
        and set(sine["totals"]) == set(FIELDS)
        and len(excluded) == 4,
        "wrong sine reference",
    )
    require(set(ramps) == set(TRAIN + HOLD + CONTROL), "sweep set changed")
    sets = {}
    for name, h in sorted(ramps.items()):
        rs = {}
        for label in FIELDS:
            t = sine["totals"][label]
            idx, offset = active(label, excluded)
            require(len(idx) == t["count"] and set(t["products"]) == set(ramps), "wrong dimensions")
            y = [h[i + offset] for i in idx]
            rs[label] = coefficient(
                t["count"],
                int(t["sum"]),
                int(t["squares"]),
                sum(y),
                sum(x * x for x in y),
                int(t["products"][name]),
            )
        sets[name] = dict(
            correlation=rs,
            widest=peaks(h),
            matched=len(excluded.intersection(peaks(h))),
            medians=groups(h, sum(h) / len(h), 1),
        )
    groupset = {}
    for name, ids in (("rp2040", TRAIN + HOLD), ("rp2350", CONTROL)):
        group = {}
        for label in FIELDS:
            seq = [sets[k]["correlation"][label] for k in ids]
            group[label] = dict(min=min(seq), median=median(seq), max=max(seq))
        groupset[name] = dict(ranges=group, all_four=sum(sets[k]["matched"] == 4 for k in ids))
    return dict(
        format="nullbench-cross-lab-shape/1",
        comparison="retrospective correspondence, no pair replication",
        window=[min(INTERIOR), max(INTERIOR)],
        sine=sine,
        devices=sets,
        groups=groupset,
    )


def validate(path=PROOF, source=None, write=False):
    if write:
        require(source is not None, "an independent numerical listing is required")
    ramps = {k: v["histogram"] for k, v in read_adc(ADC).items()}
    if source:
        dnl = listing(Path(source).read_text(encoding="utf-8"))
        sine = reduce_rows(dnl, ramps)
    else:
        sine = read(path)["sine"]
    result = evaluate(sine, ramps)
    if write:
        put_once(path, (canonical(result) + "\n").encode())
    require(read(path) == result, "cross-lab shape evidence changed")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=PROOF)
    p.add_argument("--listing", type=Path, help="saved published HTML or 4095 numerical rows")
    p.add_argument("--write", action="store_true")
    a = p.parse_args()
    r = validate(a.out, a.listing, a.write)
    print(canonical(r["groups"]))
    print(r["sine"]["integer_sha256"], r["sine"]["peaks"])
