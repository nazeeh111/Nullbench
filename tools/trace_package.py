"""Build a reproducible offline viewer and planning app from a source checkout."""

from __future__ import annotations

import argparse
import hashlib
import io
import zipfile
from pathlib import Path

from nullbench.model import canonical, require
from nullbench.storage import put, put_once
from tools.trace_lab import view

MODULES = {
    "tools": """__init__ audit bandwidth branch_box census covering crossing crossing_spice
 driver_data driver_policy driver_trial evaluate fixed_trace freeze hypotheses impedance
 inverse locate next_probe population portproof precision redesign_lock repeatability
 resonance resonance_trial spicecheck stable_suite trace_audit trace_cases trace_delivery
 trace_explain trace_host trace_io trace_lab weaver_check""",
    "nullbench": """__init__ agent batches design emulator forest journal model netlist
 plan reserve rp sandbox search storage""",
}
MAIN = """import sys
if len(sys.argv)>1 and sys.argv[1] in ('precision','impedance'):
    mode=sys.argv.pop(1)
    if mode=='precision':
        from tools.precision import main
    else:
        from tools.impedance import main
else:
    from tools.locate import main
main()
"""


def paths():
    names = [f"{package}/{key}.py" for package, keys in MODULES.items() for key in keys.split()]
    names += ["studio/trace.html", "studio/trace.js", "studio/trace.css"]
    names += [
        "output/trace/" + key + ".json"
        for key in (
            "circuits/summary",
            "drivers/summary",
            "drivers/purifi/choices",
            "resonance/summary",
            "long/summary",
            "precision/summary",
            "repeat/summary",
            "rehearsal",
            "controller/unit",
            "controller/control",
            "controller/confirmation",
        )
    ]
    for key in ("bo-encl", "huawei-resonator-1", "huawei-vented-1", "libratone_3inch"):
        names += [
            f"output/trace/drivers/{key}/choices.json",
            f"output/trace/resonance/{key}/search.json",
            f"output/trace/resonance/{key}/repeat.json",
        ]
    return sorted(names)


def pack():
    html = view().encode()
    live = view(live=True).encode()
    bundle = {"__main__.py": MAIN.encode(), "viewer/Trace.html": html, "viewer/live.html": live}
    for path in paths():
        p = Path(path)
        require(
            p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(Path.cwd()),
            "missing source " + path,
        )
        blob = p.read_bytes()
        require(
            len(blob) <= 1_500_000 and b"\0" not in blob and blob.decode("utf-8"),
            "unexpected asset " + path,
        )
        bundle[path] = blob
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, blob in sorted(bundle.items()):
            put(z, name, blob)
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z:
        require(
            sorted(bundle) == z.namelist()
            and all(z.read(name) == blob for name, blob in bundle.items()),
            "different app readback",
        )
    return {"Trace.html": html, "Trace.pyz": out.getvalue()}


def build(destination, check=False):
    require(not destination.is_symlink(), "invalid output folder")
    built = pack()
    for name, content in built.items():
        target = destination / name
        require(
            not target.is_symlink()
            and (not target.exists() or target.is_file() and target.read_bytes() == content),
            "output changed. Choose a new directory",
        )
    for name, content in built.items():
        path = destination / name
        if not check:
            put_once(path, content)
        require(path.read_bytes() == content, "different portable artifact")
    return {key: hashlib.sha256(data).hexdigest() for key, data in built.items()}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("build/portable"))
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    print(canonical(build(args.out, args.check)))
