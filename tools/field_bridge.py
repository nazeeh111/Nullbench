"""Cross-check the field CSV importer and both recorded converter proposals."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_adc import FILES, Converters
from tools.field_link import reduced, sweep
from tools.field_source import ROOT, publish, sha


def run(folder, path, check=False):
    a = Converters("loop", path)
    first, second = [a.get(name) for name in FILES["loop"]]
    designed = read(ROOT / "adc/discovery.json")["plans"]["loop"]
    checked = read(ROOT / "adc/verification.json")["results"]["loop"]
    fixed = read(ROOT / "adc/fixed.json")
    data = reduced(sweep(first), sweep(second))
    plan = data["calibration"]
    test = data["review"]
    require(
        designed["file"] == sha(first) and checked["file"] == sha(second),
        "different converter files",
    )
    require(
        plan["certificate"] == designed["witness"]
        and plan["model"] == fixed["model"]
        and test["dual"] == checked["test"]
        and test["repair"]["worst_q8"] == fixed["replay"][1]["worst_q8"]
        and test["regression"]["controller"] == fixed["native"],
        "different CSV interpretation",
    )
    publish(folder / "adc/link.json", data, check)
    print(digest(data), test["comparison"], test["repair"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    run(o.root, o.from_dir, o.check)


if __name__ == "__main__":
    main()
