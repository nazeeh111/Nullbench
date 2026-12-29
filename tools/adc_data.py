"""Rebuild project-owned numeric reductions from ten pinned measurement files."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import urllib.request
from pathlib import Path

from nullbench.adc import (
    BASE,
    CONTROL,
    HOLD,
    STEP,
    TRAIN,
    read_adc,
    reduce12,
    replay_adc,
)
from nullbench.model import canonical, digest, read, require, save

ROOT = Path("bench/archives/adc")
COMMIT = "5bcc701254b4bac8d68173ec598c5dc6a48e2262"
BASEURL = (
    "https://raw.githubusercontent.com/kitanokitsune/rp2040adc_correction/"
    + COMMIT
    + "/actual_adc_data/"
)


def reduce_all(raw_dir, dest):
    pinned = read(ROOT / "sources.json")
    manifest = {"revision": COMMIT, "captures": {}}
    dest.mkdir(exist_ok=True, parents=True)
    for name in (*TRAIN, *HOLD, *CONTROL):
        csv = raw_dir / (name + ".csv")
        data = csv.read_bytes()
        spec = pinned[name]
        require(hashlib.sha256(data).hexdigest() == spec["sha256"], f"{name} source mismatch")
        groups = []
        hist = [0] * 4096
        for i, row in enumerate(data.splitlines()):
            code, *values = map(int, row.split(b","))
            require(code == i, "nonmonotone ADC stimulus")
            groups.append(reduce12(values))
            for x in values:
                hist[x] += 1
        require(len(groups) == 32768, "incomplete ramp")
        payload = {"groups": groups, "histogram": hist}
        with gzip.GzipFile(filename=str(dest / (name + ".json.gz")), mode="wb", mtime=0) as f:
            f.write(canonical(payload).encode())
        manifest["captures"][name] = {
            "raw_sha256": spec["sha256"],
            "reduction_sha256": digest(payload),
        }
    save(dest / "manifest.json", manifest)
    result = replay_adc(read_adc(dest))
    # Small numeric witness extracts allow independent median reconstruction.
    rows = {}
    for name, r in result["records"].items():
        data = (raw_dir / (name + ".csv")).read_bytes().splitlines()
        levels = {d + off for d in BASE for off in (0, STEP)} | set(r["added"]["duty"])
        rows[name] = {str(i): list(map(int, data[i].split(b",")[1:])) for i in sorted(levels)}
    save(dest / "witness-rows.json", rows)


def fetch(raw_dir):
    raw_dir.mkdir(exist_ok=True, parents=True)
    for name, row in read(ROOT / "sources.json").items():
        url = BASEURL + "data_" + name[:6] + "/" + name + ".csv"
        require(row["source"] == url, "source URL differs")
        path = raw_dir / (name + ".csv")
        if path.exists():
            require(
                hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"],
                "existing file differs",
            )
            continue
        with urllib.request.urlopen(url, timeout=60) as f:
            data = f.read(3000000)
        require(hashlib.sha256(data).hexdigest() == row["sha256"], "download mismatch")
        with path.open("xb") as f:
            f.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", type=Path, default=Path(".work/adc"))
    parser.add_argument("--dest", type=Path, default=Path(".work/reduced"))
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download:
        fetch(args.raw)
    reduce_all(args.raw, args.dest)
    print("Reduced and verified ten ADC sweeps")
