"""Reproducible standard-library application, with no input archive or external calls."""

from __future__ import annotations

import argparse
import io
import zipfile
from pathlib import Path

from nullbench.model import require
from nullbench.storage import put, put_once
from tools.field_monitor import path_guard
from tools.field_source import sha
from tools.fieldcheck import lab_files

MODULES = (
    "nullbench/__init__",
    "nullbench/model",
    "nullbench/storage",
    "tools/__init__",
    "tools/field_adc",
    "tools/field_fixed",
    "tools/field_gate",
    "tools/field_motion",
    "tools/field_next",
    "tools/field_response",
    "tools/field_schedule",
    "tools/field_words",
    "tools/field_linear",
    "tools/field_link",
    "tools/field_charge",
    "tools/field_sparse",
    "tools/field_monitor",
    "tools/field_pair",
    "tools/field_source",
    "tools/fieldcheck",
)


def pack():
    assets = lab_files()
    files = {"__main__.py": b"from tools.fieldcheck import main\nraise SystemExit(main())\n"}
    for name in MODULES:
        p = Path(name + ".py")
        require(p.resolve() == Path.cwd() / p and p.is_file(), "nonlocal source")
        files[str(p)] = p.read_bytes()
    for key, value in assets.items():
        files["example/" + key] = value
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in sorted(files.items()):
            put(z, k, v)
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
        require(
            sorted(files) == z.namelist() and all(z.read(k) == v for k, v in files.items()),
            "damaged pack",
        )
    return {"Fieldcheck.pyz": buf.getvalue(), "Fieldcheck.html": assets["Fieldcheck.html"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?", default=Path("build/field-portable"))
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    dest = path_guard(a.folder)
    bundle = pack()
    for k, v in bundle.items():
        f = dest / k
        if a.check or f.exists() or f.is_symlink():
            require(f.is_file() and not f.is_symlink() and f.read_bytes() == v, "different output")
    for k, v in bundle.items():
        if not a.check:
            put_once(dest / k, v)
        print(sha(v), k)


if __name__ == "__main__":
    main()
