"""Recompute both converter experiments from their original public sources.

No input is persisted. --download-ramps reads ten pinned GitHub CSVs in
memory. Use --raw for local ramps. --listing checks the independent study
from the article instead of replaying its six saved window sums.
"""

from __future__ import annotations

import argparse
import hashlib
import ssl
import sys
import urllib.request
from pathlib import Path

from nullbench.adc import CONTROL, HOLD, TRAIN, reduce12, replay_adc
from nullbench.model import canonical, digest, read, require
from tools import adc_shape, width
from tools.adc_data import BASEURL
from tools.archives import cross

MAX_BLOB = 3_000_000


def read_source(path, url, download):
    if not download:
        require(
            path is not None and path.is_file() and path.stat().st_size <= MAX_BLOB,
            "missing or oversized input",
        )
        return path.read_bytes()
    require(path is None and url in URLS, "unknown source")
    ctx = ssl.create_default_context()
    if sys.platform == "darwin" and Path("/etc/ssl/cert.pem").is_file():
        ctx.load_verify_locations(cafile="/etc/ssl/cert.pem")
    try:
        response = urllib.request.urlopen(url, context=ctx, timeout=60)
    except OSError as exc:
        raise ValueError(
            "unable to read " + url + " (" + str(exc) + "). Use local --raw and --listing."
        ) from exc
    with response:
        require(
            response.status == 200 and response.url == url, "different public measurement location"
        )
        blob = response.read(MAX_BLOB + 1)
    require(0 < len(blob) <= MAX_BLOB, "empty or oversized download")
    return blob


def location(name):
    return BASEURL + "data_" + name[:6] + "/" + name + ".csv"


URLS = {location(name) for name in TRAIN + HOLD + CONTROL}


def ramp(blob, expected):
    require(
        hashlib.sha256(blob).hexdigest() == expected["raw_sha256"],
        "measurement file differs from published revision",
    )
    halves = [[0] * 4096 for _ in range(2)]
    medians = []
    for i, line in enumerate(blob.splitlines()):
        level, *row = map(int, line.split(b","))
        require(level == i and i < 32768, "wrong ramp order")
        medians.append(reduce12(row))
        for j, x in enumerate(row):
            halves[j // 6][x] += 1
    require(len(medians) == 32768, "wrong ramp length")
    hist = [x + y for x, y in zip(*halves, strict=True)]
    reduced = dict(groups=medians, histogram=hist)
    require(digest(reduced) == expected["reduction_sha256"], "incorrect conversion reduction")
    return reduced, halves


def check(raw=None, source=None, *, download=False):
    require(
        download == (raw is None),
        "choose either --raw or --download-ramps",
    )
    cfg, manifest = width.freeze()
    sources = read(adc_shape.ADC / "sources.json")
    records = {}
    halves = {}

    def add(name):
        declared = manifest["captures"][name]
        require(
            sources[name]["sha256"] == declared["raw_sha256"]
            and sources[name]["source"] == location(name),
            "incorrect source",
        )
        data = read_source(None if download else raw / (name + ".csv"), location(name), download)
        records[name], halves[name] = ramp(data, declared)

    for name in TRAIN:
        add(name)
    selected = width.select({k: v["histogram"] for k, v in records.items()})
    require(
        selected == read(width.ROOT / "suite.json"), "original ramps select a different assertion"
    )
    for name in HOLD + CONTROL:
        add(name)
    saved = read(width.ROOT / "observations.json")
    observed = {
        name: [width.subset(x, selected) for x in groups] for name, groups in halves.items()
    }
    require(
        observed == {k: v for k, v in saved.items() if k != width.SINE},
        "different ramp window totals",
    )
    sine_entries = 0
    if source is not None:
        sine = read_source(source, adc_shape.SOURCE, False)
        dnl = adc_shape.listing(sine.decode("utf-8"))
        hist = {k: r["histogram"] for k, r in records.items()}
        statistics = adc_shape.reduce_rows(dnl, hist)
        require(
            statistics["integer_sha256"] == cfg["sine"]
            and adc_shape.evaluate(statistics, hist) == read(adc_shape.PROOF)
            and width.subset([adc_shape.SCALE + x for x in dnl], selected) == saved[width.SINE],
            "different sine comparison",
        )
        sine_entries = len(dnl)
    report = width.replay_aggregates()
    paired = replay_adc(records)
    paired["cross_validation"] = cross(records)
    expected = read("results/adc.json")
    require(
        len(paired["cross_validation"]) == 10
        and all(
            set(row["other_units"].values()) == {"fail"}
            and set(row["comparisons"].values()) == {"pass"}
            for row in paired["cross_validation"]
        ),
        "calibration pair sensitivity changed",
    )
    require(
        paired["policy"] == expected["policy"]
        and ("records" not in expected or paired == expected)
        and paired["legacy_pass"] == 10
        and paired["transfer_hits"] == 3
        and paired["comparison_pass"] == 5,
        "different two-level experiment",
    )
    return dict(
        evidence="archived measurements, retrospective application limits",
        fresh_devices=0,
        conversions=paired["conversions"],
        sine_entries=sine_entries,
        sine_basis="original listing" if sine_entries else "saved window totals",
        width=dict(
            selected=selected["additional"],
            totals=report["totals"],
            agreeing_halves=report["agreeing_halves"],
            sine=report["independent"]["decisions"][str(selected["additional"][0])],
            original_sine=report["independent"]["before"],
            after_sine=report["independent"]["after"],
        ),
        two_level=dict(
            calibration_pairs=len(paired["cross_validation"]),
            transfer=paired["transfer_hits"],
            controls_passed=paired["comparison_pass"],
            normalized_duty=paired["policy"]["normalized_start"],
            advance=paired["policy"]["advance"],
            selected_settings={k: v["added"]["duty"] for k, v in paired["records"].items()},
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, help="directory of ten original ramp files")
    parser.add_argument(
        "--listing", type=Path, help="article HTML or 4095 numeric rows of measured DNL"
    )
    parser.add_argument(
        "--download-ramps", action="store_true", help="read ten pinned public ramp CSVs in memory"
    )
    args = parser.parse_args()
    try:
        print(canonical(check(args.raw, args.listing, download=args.download_ramps)))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
