"""Replay published decisions from the original measurements, in discovery order.

No write option. Offline review without access to the measurement files
is a different operation, available through tools.field_review.
"""

from __future__ import annotations

import argparse
import importlib
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_source import ROOT, publish

GROUPS = (
    "drive",
    "pader",
    "ims",
    "cell",
    "transfer",
    "pair",
    "cold",
    "twin",
    "reserve",
    "episodes",
    "charge",
    "extensions",
    "external",
    "adc",
    "rings",
    "timing",
    "phase",
    "contrast",
)


def compare(group, path):
    require(group in GROUPS, "unknown study")
    print("REPLAY", group, flush=True)

    def job(module):
        return importlib.import_module("tools.field_" + module)

    if group == "phase":
        job("phasecheck").run(ROOT, path, True)
        return {
            n: digest(read(ROOT / group / (n + ".json"))) for n in ("discovery", "verification")
        }
    if group == "timing":
        job("repair").run(ROOT, path, True)
        return {
            n: digest(read(ROOT / "timing" / (n + ".json"))) for n in ("discovery", "verification")
        }
    if group == "contrast":
        for mode in ("discover", "verify"):
            job("contrast").run(ROOT, path, mode, True)
        job("rotation").run(ROOT, path, True)
        job("recurrence").stress(ROOT, path, True)
        return {
            n: digest(read(ROOT / group / (n + ".json")))
            for n in ("discovery", "verification", "extension", "sensitivity")
        }
    if group == "extensions":
        for module in ("endpoint", "portfolio"):
            job(module).run(ROOT, path, True)
        return {k: digest(read(ROOT / "cell" / (k + ".json"))) for k in ("endpoint", "portfolio")}
    if group == "charge":
        job("example").run(ROOT, path, True)
        return {"example": digest(read(ROOT / "cell/example.json"))}
    if group == "episodes":
        job("features").run(ROOT, path, True)
        return {"episodes": digest(read(ROOT / "episodes.json"))}
    if group == "drive":
        for stage in ("discover", "verify"):
            job("drive").run(ROOT, path, stage, True)
    elif group == "pader":
        job("clock").run(ROOT, path, "discover", True)
        job("gaps").run(ROOT, path, True)
    elif group == "ims":
        for stage in ("discover", "verify"):
            job("bearing").run("ims", ROOT, path, stage, True)
        job("watch").run(ROOT, path, True)
    elif group == "cell":
        for stage in ("discover", "verify"):
            job("cell").study(ROOT / "cell", path, stage, True)
        job("prune").run(ROOT, path, True)
        job("export").run(ROOT, path, True)
        job("budget").run(ROOT, path, True)
    else:
        engine = job("impedance" if group == "pair" else group)
        if group in ("pair", "cold"):
            engine.run(ROOT, path, "pilot", True)
        for stage in ("discover", "verify"):
            engine.run(ROOT, path, stage, True)
    if group == "adc":
        job("fixed").run(ROOT, path, True)
        job("bridge").run(ROOT, path, True)
        challenge = job("challenge")
        data = challenge.evaluate(path, grid=True)
        publish(ROOT / "adc/challenge.json", data, True)
        challenge.verify_grid(data["reports"], path)
    if group == "pair":
        job("frontier").run(ROOT, path, True)
    names = ["discovery", "verification"]
    names += dict(
        adc=["fixed", "link", "challenge"],
        ims=["watch"],
        pair=["pilot", "frontier"],
        cold=["pilot"],
        cell=["prune", "export", "budget"],
    ).get(group, [])
    return {name: digest(read(ROOT / group / (name + ".json"))) for name in names}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("group", choices=(*GROUPS, "all"), nargs="?", default="all")
    arg = p.add_mutually_exclusive_group(required=True)
    arg.add_argument("--from-dir", type=Path)
    arg.add_argument(
        "--download",
        action="store_true",
        help="Read pinned public measurements. A full replay transfers several GB.",
    )
    opts = p.parse_args()
    if opts.from_dir is not None:
        require(opts.from_dir.is_dir(), "missing local archive")
    groups = GROUPS if opts.group == "all" else (opts.group,)
    result = {}
    for key in groups:
        result[key] = compare(key, opts.from_dir)
        print("MATCH", key, len(result[key]), digest(result[key]), flush=True)
    print("VERIFIED", len(groups), digest(result), flush=True)


if __name__ == "__main__":
    main()
