"""Reproducible offline release and portable CLI. No project-local secrets or captures."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import tempfile
import zipfile
from pathlib import Path

from nullbench.model import read, require
from nullbench.storage import put

CLI = Path("output/nullbench.pyz")
KIT = Path("output/Nullbench-kit.zip")
TOP = "Nullbench/"
EXPLICIT = [
    "README.md",
    "Nullbench.html",
    "pyproject.toml",
    "Makefile",
    "output/Nullbench-instruments.zip",
    "output/pdf/Nullbench.pdf",
    "output/adc-audit.json",
    "output/adc-shape.json",
    "output/casebook.csv",
    "output/casebook.json",
    "output/diode-audit.json",
    "output/diodes.json",
    "output/spectrum.json",
    "output/sensitivity.json",
    "output/sensitivity.csv",
    "output/measured-trials.json",
]
ROOTS = (
    "bench",
    "docs",
    "examples",
    "instruments",
    "nullbench",
    "results",
    "studio",
    "tests",
    "tools",
    "output/crossing",
    "output/transient",
    "output/active",
    "output/hunt",
    "output/redesign",
    "output/enumeration",
    "output/variation",
    "output/sequence",
    "output/schedule",
    "output/installed",
    "output/batch",
    "output/width",
    "output/limit",
    "output/branch-contest",
    "output/derived",
)
TYPES = {
    ".kicad_pcb",
    ".raw",
    ".bin",
    ".gbr",
    ".drl",
    ".svg",
    ".csv",
    ".json",
    ".gz",
    ".py",
    ".cpp",
    ".md",
    ".s2p",
    ".html",
    ".css",
    ".js",
    ".mjs",
    ".cir",
    ".ttf",
    ".txt",
}


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def safe(name):
    parts = name.split("/")
    require(
        name
        and all(p and not p.startswith(".") and p != "__pycache__" for p in parts)
        and not any(c in name for c in "\n\r\\:\x00"),
        f"unsupported file path {name!r}",
    )


def entries():
    selected = set(EXPLICIT)
    for root in (*ROOTS, "output/reserve", "output/extension"):
        folder = Path(root)
        require(folder.is_dir() and not folder.is_symlink(), f"missing source directory {root}")
        for parent, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
            require(all(not (Path(parent) / d).is_symlink() for d in dirs), "unexpected symlink")
            for name in files:
                if name.startswith(".") or name.endswith((".pyc", ".pyo")):
                    continue
                p = Path(parent) / name
                require(
                    p.suffix in TYPES
                    or p.as_posix() == "instruments/fixture/Ridge-fabrication.zip"
                    or name in {"LICENSE", "COPYING"},
                    f"unreviewed file {p}",
                )
                selected.add(p.as_posix())
    for name in sorted(selected):
        safe(name)
        p = Path(name)
        require(
            not p.is_symlink() and p.is_file() and p.resolve().is_relative_to(Path.cwd()),
            f"not a regular project member {p}",
        )
        if p.name == "intent.json" and name.startswith(
            ("results/waveforms/", "output/batch/captures/", "output/installed/captures/")
        ):
            require(read(p)["source"] == "synthetic", "refusing to include live capture")
        yield name, p.read_bytes()


def archive(files, prefix=""):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as out:
        for name, content in sorted(files.items()):
            safe(name)
            put(out, prefix + name, content)
    data = raw.getvalue()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        require(z.testzip() is None and len(z.namelist()) == len(files), "archive validation")
        for name, content in files.items():
            require(z.read(prefix + name) == content, f"bad packaged member {name}")
    return data


def manifest(files):
    return "".join(f"{sha(content)}  {name}\n" for name, content in sorted(files.items())).encode(
        "utf-8"
    )


def check(root):
    root = Path(root).resolve(strict=True)
    listing = root / "SHA256SUMS"
    require(not listing.is_symlink() and listing.is_file(), "missing release manifest")
    seen = set()
    for item in listing.read_text(encoding="utf-8").splitlines():
        identifier, delimiter, name = item.partition("  ")
        require(
            delimiter and re.fullmatch("[0-9a-f]{64}", identifier) and name not in seen,
            "damaged checksum list",
        )
        safe(name)
        p = root / name
        require(
            not p.is_symlink() and p.is_file() and p.resolve().is_relative_to(root),
            f"missing {name}",
        )
        require(sha(p.read_bytes()) == identifier, f"checksum mismatch {name}")
        seen.add(name)
    require(
        set(EXPLICIT + [CLI.as_posix(), "tools/package.py", "nullbench/app.py"]) <= seen,
        "incomplete release",
    )
    print("Checked", len(seen), "files from the delivery manifest")
    return len(seen)


def publish(p, data, marker):
    require(not p.is_symlink() and not p.parent.is_symlink(), "unexpected link")
    if p.exists():
        if p.read_bytes() == data:
            return
        with zipfile.ZipFile(p) as old:
            require(
                old.testzip() is None and marker in old.namelist(), f"preserve existing file {p}"
            )
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=p.parent, prefix=".release-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        require(Path(temp).read_bytes() == data, "incomplete release file")
        os.chmod(temp, 0o644)
        os.replace(temp, p)
        require(p.read_bytes() == data, "write did not persist")
    finally:
        Path(temp).unlink(missing_ok=True)


def package():
    files = dict(entries())
    main = b"from nullbench.app import main\nraise SystemExit(main())\n"
    core = {k: v for k, v in files.items() if k.startswith("nullbench/") and k.endswith(".py")}
    cli = archive({**core, "__main__.py": main})
    with zipfile.ZipFile(io.BytesIO(files["output/Nullbench-instruments.zip"])) as bench:
        require(bench.testzip() is None, "bad instrument kit")
        for member in bench.namelist():
            if member.startswith(
                ("instruments/", "tools/", "bench/", "docs/", "examples/", "output/")
            ):
                require(
                    member in files and bench.read(member) == files[member],
                    f"instrument file changed {member}",
                )
        for name, content in core.items():
            require(bench.read(name) == content, "rebuild instrument pack before release")
        for name in [
            "tools/pico.py",
            "instruments/pico/nullbench_pico.py",
            "instruments/pico/verification.json",
        ]:
            require(bench.read(name) == files[name], f"stale instrument file {name}")
    files[CLI.as_posix()] = cli
    files["SHA256SUMS"] = manifest(files)
    bundle = archive(files, TOP)
    publish(CLI, cli, "nullbench/app.py")
    publish(KIT, bundle, TOP + "SHA256SUMS")
    for p in [
        CLI,
        KIT,
        Path("output/Nullbench-instruments.zip"),
        Path("Nullbench.html"),
        Path("output/pdf/Nullbench.pdf"),
    ]:
        print(sha(p.read_bytes()), p.as_posix())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", type=Path, help="check an extracted distribution")
    option = p.parse_args()
    if option.check:
        check(option.check)
    else:
        package()
