"""Audit a separate native readout on the nine fresh two-axis recordings.

This adapter uses decimal text and the original sensor order, without NumPy.
It supplies the exact acquisition format accepted by the passive C++ meter.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from decimal import Decimal
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_source import ROOT, publish, sha
from tools.field_transfer import Additional

N = 20480
TICKS = re.compile(r"-?[0-9]{1,2}\.[0-9]{1,3}")


def signal(line):
    vals = line.split()
    require(len(vals) == 8 and all(TICKS.fullmatch(v) for v in vals), "bad waveform columns")
    numbers = [int(Decimal(v) * 1000) for v in vals]
    require(max(map(abs, numbers)) <= 32000, "out of range")
    return numbers


def channel_order(position, controls):
    require(
        sorted([position, *controls]) in ([1, 2, 3], [1, 2, 4], [1, 3, 4], [2, 3, 4]),
        "invalid position",
    )
    return [2 * (p - 1) + axis for axis in (0, 1) for p in (position, *controls)]


def prepare(raw, plan, baseline):
    n = plan["samples"]
    require(n in [320 << j for j in range(7)], "invalid exposure")
    order = channel_order(plan["position"], plan["controls"])
    scalars = [baseline[c % 2][c // 2] for c in order]
    rows = raw.decode("ascii").splitlines()
    require(len(rows) == N, "incomplete frame")
    result = [" ".join(str(v) for v in (n, *scalars))]
    for row in rows[:n]:
        data = signal(row)
        result.append(" ".join(str(data[k]) for k in order))
    return ("\n".join(result) + "\n").encode()


def native(engine, block):
    binary = engine.resolve(strict=True)
    require(binary.is_file() and not engine.is_symlink(), "supply a compiled local meter")
    task = subprocess.run([str(binary)], input=block, capture_output=True, timeout=15, check=True)
    text = task.stdout.decode("ascii")
    require(re.fullmatch(r"-?[0-9]{1,18} -?[0-9]{1,18} [01]\n", text), "unknown meter response")
    a, b, ok = map(int, text.split())
    require(ok == int(min(a, b) > 0), "meter disagreement")
    return [a, b]


def audit(source, engine):
    original = read(ROOT / "twin/discovery.json")["decisions"]
    result = []
    seen = set()
    for study in ("twin", "reserve"):
        designs = read(ROOT / study / "discovery.json")
        if study == "twin":
            designs = designs["decisions"]
        record = read(ROOT / study / "verification.json")
        for plan, checks in zip(designs["proposals"], record["checks"], strict=True):
            for proof in checks["trials"]:
                j = proof["index"]
                require(j not in seen, "reused frame")
                seen.add(j)
                capture = source.get(source.names["first"][j])
                require(sha(capture) == proof["file"], "different recording")
                block = prepare(capture, plan, original["calibration"])
                measured = native(engine, block)
                require(measured == proof["clearance"], "native and Python readings disagree")
                result.append(
                    dict(
                        study=study,
                        index=j,
                        position=plan["position"],
                        samples=plan["samples"],
                        capture=sha(capture),
                        request=sha(block),
                        scores=measured,
                    )
                )
    return dict(
        format="nullbench-field-meter/1",
        source=sha(Path("instruments/field_meter.cpp").read_bytes()),
        results=result,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--engine", type=Path, required=True, help="Path to the locally compiled field_meter.cpp"
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-dir", type=Path)
    src.add_argument("--download", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT / "meter.json")
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    record = audit(Additional(a.from_dir), a.engine)
    publish(a.out, record, a.check)
    print("Native meter matched", len(record["results"]), "frames.", digest(record))


if __name__ == "__main__":
    main()
