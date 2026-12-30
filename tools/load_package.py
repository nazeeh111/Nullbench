"""Reproducible offline app. Only allowlisted local Python, UI and derived data."""

from __future__ import annotations

import argparse
import hashlib
import io
import zipfile
from pathlib import Path

from nullbench.model import require
from nullbench.storage import put, put_once
from tools.loadline import examples

MODULES = {
    "nullbench": "__init__ agent emulator forest model netlist plan rp search storage",
    "tools": """__init__ loadline load_balance load_bench load_cases load_closure load_drift
        load_geometry load_iq load_lab load_plan load_power load_scout load_seek load_session load_showcase load_trim""",
}
MAIN = """import sys
if len(sys.argv)>1 and sys.argv[1]=='balance':
    sys.argv.pop(1)
    from tools.load_balance import main
elif len(sys.argv)>1 and sys.argv[1]=='power':
    sys.argv.pop(1)
    if '--csv' not in sys.argv:
        raise SystemExit('For local power readings supply power --csv FILE. Archive replay uses the source checkout.')
    from tools.load_power import main
elif len(sys.argv)>1 and sys.argv[1]=='trim':
    sys.argv.pop(1)
    if '--csv' not in sys.argv:
        raise SystemExit('For a local correction supply trim --csv FILE. Archive replay uses the source checkout.')
    from tools.load_trim import main
else:
    from tools.loadline import main
raise SystemExit(main())
"""


def members():
    for package, names in MODULES.items():
        for name in names.split():
            yield f"{package}/{name}.py"
    for suffix in ("js", "html", "css"):
        yield "studio/loadline." + suffix


def pack():
    demo = examples()
    bundle = {
        "__main__.py": MAIN.encode(),
        **{"example/" + name: value for name, value in demo.items()},
    }
    for path in members():
        src = Path(path)
        require(
            src.is_file() and not src.is_symlink() and src.resolve().is_relative_to(Path.cwd()),
            "missing app member",
        )
        blob = src.read_bytes()
        require(
            len(blob) < 500_000 and b"\0" not in blob and blob.decode("utf-8"),
            "unexpected app asset",
        )
        bundle[path] = blob
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, body in sorted(bundle.items()):
            put(z, name, body)
    data = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        require(
            z.namelist() == sorted(bundle) and all(z.read(n) == raw for n, raw in bundle.items()),
            "corrupt app export",
        )
    return {"Loadline.pyz": data, "Loadline.html": demo["Loadline.html"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?", default=Path("build/portable"))
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    require(not a.folder.is_symlink(), "invalid destination")
    release = pack()
    for name, raw in release.items():
        out = a.folder / name
        if a.check or out.exists() or out.is_symlink():
            require(
                out.is_file() and not out.is_symlink() and out.read_bytes() == raw,
                "different portable file",
            )
    for name, raw in release.items():
        if not a.check:
            put_once(a.folder / name, raw)
        print(hashlib.sha256(raw).hexdigest(), name)


if __name__ == "__main__":
    main()
