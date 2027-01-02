"""Check the compiled decoder against all sums and the original calibration and repeat data."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from nullbench.model import digest, read, require
from tools.field_adc import FILES, Converters, parse
from tools.field_fixed import cpp
from tools.field_source import ROOT, sha


def native(source, engine):
    report = read(ROOT / "adc/fixed.json")
    model = report["model"]
    candidate = Path("instruments/field_decoder.cpp").read_bytes()
    require(candidate == cpp(model) and sha(candidate) == report["native"], "wrong code")
    raw = [source.get(name) for name in FILES["loop"]]
    require([sha(b) for b in raw] == [report["calibration"], report["evaluation"]], "wrong board")
    lines = [[str(v.x) for v in parse("loop", b)[0]] for b in raw]
    text = "\n".join(lines[0] + 4 * lines[1]) + "\n"
    require(engine.is_file() and not engine.is_symlink(), "compile the native proof locally")
    task = subprocess.run(
        [str(engine.resolve())], text=True, input=text, capture_output=True, check=True, timeout=90
    )
    values = [line.split() for line in task.stdout.splitlines()]
    bounds = report["full"]
    require(
        values[0]
        == [
            "domain",
            *[str(bounds[k]) for k in ("positions", "first_q8", "last_q8", "max_step_q8")],
        ],
        "incorrect output range",
    )
    counts = [(int(x[1]), int(x[2])) for x in values if x[0] == "shift"]
    require(counts == list(enumerate(model["compatible_shapes"])), "different slope counts")
    shapes = [list(map(int, x[1:])) for x in values if x[0] == "shape"]
    require(
        len(shapes) == 1
        and shapes[0][:3] == [model["knee_slot"], *model["slopes"]]
        and shapes[0][3] <= model["anchor"] <= shapes[0][4],
        "different lowest-cost decoder",
    )
    measured = [list(map(int, x[1:])) for x in values if x[0] == "grid"]
    expected = [
        [r["guard_milli"], len(r["misses"]), r["worst_q8"], r["worst_index"]]
        for r in report["replay"]
    ]
    require(measured == expected, "compiled sweep differs")
    return dict(shapes=shapes, counts=counts, observations=measured, domain=bounds["positions"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine", type=Path, required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--from-dir", type=Path)
    g.add_argument("--download", action="store_true")
    a = p.parse_args()
    result = native(Converters("loop", a.from_dir), a.engine)
    print("Independent integer check", digest(result), result)


if __name__ == "__main__":
    main()
