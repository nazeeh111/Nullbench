"""Optional direct comparison of the published sine vector and ten raw ramp files.

This reader deliberately does not import Nullbench or use the stored histograms.
Requires numpy and the number-only listing, one decimal value per line.
"""

import argparse
import hashlib
import json
from pathlib import Path


def audit(raw, numbers, evidence):
    import numpy as np

    summary = json.loads(Path(evidence).read_text())
    sine = np.loadtxt(numbers)
    if sine.shape != (4095,) or not np.all(np.isfinite(sine)):
        raise ValueError("expected the complete numerical width vector")
    index = np.arange(64, 4032)
    peaks = np.sort(index[np.argsort(sine[index])[-4:]])
    if peaks.tolist() != [x["code"] for x in summary["sine"]["peaks"]]:
        raise ValueError("different transition codes")
    sources = json.loads(Path("bench/archives/adc/manifest.json").read_text())
    n = 0
    worst = 0.0
    for unit, meta in sources["captures"].items():
        f = Path(raw) / f"{unit}.csv"
        if hashlib.sha256(f.read_bytes()).hexdigest() != meta["raw_sha256"]:
            raise ValueError("wrong ramp content")
        sweep = np.loadtxt(f, delimiter=",", dtype=np.int64)
        if sweep.shape != (32768, 13) or not np.array_equal(np.arange(32768), sweep[:, 0]):
            raise ValueError("incorrect ramp")
        bins = np.bincount(sweep[:, 1:].ravel(), minlength=4096)
        if len(bins) != 4096:
            raise ValueError("out of range")
        for name, shift in (
            ("interior", 0),
            ("without_peaks", 0),
            ("shift_left", -1),
            ("shift_right", 1),
        ):
            x = index if name == "interior" else np.setdiff1d(index, peaks)
            j = np.intersect1d(x, x - shift)
            observed = float(np.corrcoef(sine[j], bins[j + shift])[0, 1])
            ref = summary["devices"][unit]["correlation"][name]
            delta = abs(observed - ref)
            if not delta < 5.2e-8:
                raise ValueError(f"correlation mismatch {unit} {name}")
            worst = max(worst, delta)
            n += 1
    if n != 40:
        raise ValueError("missing unit")
    print(n, "coefficients from raw sweeps and published DNL. Largest absolute difference", worst)
    return worst


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", required=True, type=Path)
    p.add_argument("--listing", required=True, type=Path)
    p.add_argument("--report", type=Path, default=Path("output/adc-shape.json"))
    opt = p.parse_args()
    audit(opt.raw, opt.listing, opt.report)
