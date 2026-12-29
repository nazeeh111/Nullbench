"""Optional check using four reviewed, pinned Circuit Weaver numerical helpers.

Requires a local, trusted source checkout. Does not fetch a package, run project
initialization or accept dynamic function names. The normal audit uses only the
saved numerical evidence and the separately implemented published screens.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import math
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from nullbench.model import canonical, read, require
from nullbench.storage import put_once
from tools.crossing import ROOT, verify_locked

SOURCES = {
    "spice_runner.py": (
        "587c42f61b198d57756d9408d6caca3e63212adea10db983e3950026034863bb",
        ("_parse_raw_ascii", "_validate_raw_evidence", "_extract_metrics"),
    ),
    "simulation.py": (
        "fca676269168a3ee395e6c806c1deeab9270c94f8e10452aaeb19eaf798632b3",
        ("_verify_targets",),
    ),
}


def reviewed_functions(source):
    lock = verify_locked()["circuit-weaver"]
    namespace = dict(re=re, math=math, Path=Path, Any=Any, SimulationResult=SimpleNamespace)
    for name, (sha, selected) in SOURCES.items():
        relative = "src/circuit_weaver/" + name
        raw = (Path(source) / relative).read_bytes()
        require(
            hashlib.sha256(raw).hexdigest() == sha == lock["digests"][relative],
            "different comparator revision",
        )
        tree = ast.parse(raw, filename=relative)
        items = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in selected]
        require(
            tuple(n.name for n in items) == selected and all(not n.decorator_list for n in items),
            "unexpected helper definition",
        )
        for n in items:
            require(
                not any(isinstance(x, (ast.Import, ast.ImportFrom)) for x in ast.walk(n)),
                "unexpected import",
            )
        # Use just the audited function bodies from the two fixed upstream files.
        # Imports and all unrelated top-level initialization are deliberately absent.
        code = compile(ast.Module(body=items, type_ignores=[]), relative, "exec")
        exec(code, namespace)
    return namespace


def grade(fn, data):
    fn["_validate_raw_evidence"](data, "ac")
    metrics = fn["_extract_metrics"](data, "ac", dict(input_trace="v(VIN)", output_trace="v(VOUT)"))
    item = SimpleNamespace(metrics=metrics, evidence_verified=True, target_checks={})
    notes = []
    fn["_verify_targets"](
        item, dict(bandwidth_hz_min=1580, bandwidth_hz_max=1605), "RC_LOWPASS", notes
    )
    return dict(hz=metrics["bandwidth_hz"], checks=item.target_checks)


def replay(source, folder=ROOT):
    fn = reviewed_functions(source)
    result = {}
    for name in ("reference", "candidate"):
        original, _ = fn["_parse_raw_ascii"](folder / f"{name}-weaver.raw")
        tests = {"original": grade(fn, original)}
        for mode in ("nominal", "bounded"):
            point, _ = fn["_parse_raw_ascii"](folder / f"{name}-{mode}.raw")
            require(
                set(original) == set(point) and len(point["frequency"]) == 1,
                "setting record missing",
            )
            index = next(
                i
                for i, h in enumerate(original["frequency"])
                if h.real > point["frequency"][0].real
            )
            expanded = {
                k: series[:index] + point[k] + series[index:] for k, series in original.items()
            }
            tests[mode] = grade(fn, expanded)
        result[name] = tests
    return dict(
        format="nullbench-upstream-comparator/1",
        helpers={k: list(v[1]) for k, v in SOURCES.items()},
        revision=verify_locked()["circuit-weaver"]["revision"],
        outcomes=result,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--source", type=Path, required=True, help="trusted local Circuit Weaver repository"
    )
    p.add_argument("--folder", type=Path, default=ROOT)
    p.add_argument("--write", action="store_true")
    a = p.parse_args()
    proof = replay(a.source, a.folder)
    path = a.folder / "weaver-replay.json"
    if a.write:
        put_once(path, (canonical(proof) + "\n").encode())
    require(proof == read(path), "upstream metric replay changed")
    print(proof)
