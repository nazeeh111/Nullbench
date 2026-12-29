"""Generate and independently read every AC grid of the active-filter experiment."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import math
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

from nullbench.forest import atlas
from nullbench.model import Spec, canonical, digest, read, require
from nullbench.storage import put, put_once
from tools.active_freeze import locked
from tools.census import run_program
from tools.opamps import cases, parts, response, voltage

CACHE = Path(".work/active")
COMPANION = Path("output/Nullbench-active-grids.zip")


def deck(s, k):
    lines = parts(s.name, k)
    lines += [".save v(out)", ".control", "set noaskquit", "set wr_singlescale", "set numdgt=15"]
    for i, b in enumerate(s.bands):
        lines.extend([f"ac lin {b.hi - b.lo + 1} {b.lo} {b.hi}", f"wrdata band{i}.txt v(out)"])
    lines += ["quit", ".endc", ".end", ""]
    return "\n".join(lines)


def solver(exe, cwd, s, text):
    (cwd / "active.cir").write_text(text)
    outputs = [cwd / f"band{i}.txt" for i in range(len(s.bands))]
    require(not any(p.exists() for p in outputs), "stale active solver files")
    session = subprocess.run(
        [str(exe), "-n", "-b", "active.cir"],
        cwd=cwd,
        env=dict(HOME=str(cwd), SPICE_SCRIPTS=str(cwd), PATH=os.defpath, LC_ALL="C"),
        capture_output=True,
        text=True,
        timeout=60,
    )
    require(
        session.returncode == 0
        and not session.stderr.strip()
        and not any(u in session.stdout.lower() for u in ("warning:", "error:"))
        and all(p.is_file() for p in outputs),
        "bad solver output " + session.stderr[:140] + session.stdout[-140:],
    )
    raw = b"".join(f.read_bytes() for f in outputs)
    for f in outputs:
        f.unlink()
    return raw


def values(raw, s):
    lines = iter(raw.splitlines())
    for band in s.bands:
        for h in range(band.lo, band.hi + 1):
            line = next(lines, b"")
            require(len(line.split()) == 3, "missing data in external response")
            f, x, y = map(float, line.split())
            require(
                abs(f - h) < 0.00001 and math.isfinite(x) and math.isfinite(y),
                "misaligned or nonfinite AC sample",
            )
            yield h, complex(x, y), band
    require(next(lines, None) is None, "surplus AC rows")


def verify_grid(s, k, data):
    r, _ = response(s.name, k)
    intervals = atlas(s, r)["ranges"]
    head = {key: 0 for key in intervals}
    count = 0
    maxerr = 0
    for h, z, band in values(data, s):
        count += 1
        maxerr = max(maxerr, abs(z - voltage(r, h)))
        g = abs(z)
        for recipe in s.recipes:
            u = recipe.guard
            label = (
                "fail"
                if g + u < band.minimum or g - u > band.maximum
                else "pass"
                if max(0, g - u) >= band.minimum and g + u <= band.maximum
                else "uncertain"
            )
            entries = intervals[recipe.name]
            while entries[head[recipe.name]][1] < h:
                head[recipe.name] += 1
            low, high, goal = entries[head[recipe.name]]
            if not (low <= h <= high and goal == label):
                raise ValueError(f"{s.name} {h} Hz {g} {label} instead of {goal}")
    require(maxerr < 1e-6 and count * len(s.recipes) == s.size, f"{s.name} solver error {maxerr}")
    return dict(points=count, labels=s.size, worst_delta=float(f"{maxerr:.3g}"))


def code(s, key):
    return s.name + "-" + key


def job_id(s, k, engine):
    return digest([deck(s, k), engine])


def measure(cache, exe=None, subset=0):
    study = locked()
    cache.mkdir(parents=True, exist_ok=True)
    if exe:
        program, engine = run_program(exe)
        put_once(cache / "engine.json", (canonical(engine) + "\n").encode())
    else:
        engine = read(cache / "engine.json")
    files = {}
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as tmp:
        cwd = Path(tmp).resolve()
        (cwd / "spinit").touch()
        for case in cases():
            s = Spec.parse(case["spec"])
            for i, (key, k) in enumerate(
                [("reference", case["reference"]), *case["builds"].items()]
            ):
                if subset and i >= subset:
                    break
                stem = code(s, key)
                path = cache / (stem + ".txt.gz")
                request = job_id(s, k, engine)
                receipt = cache / (stem + ".json")
                if path.exists():
                    data = gzip.decompress(path.read_bytes())
                    if receipt.exists():
                        old = read(receipt)
                        require(
                            old["request"] == request
                            and old["raw_sha256"] == hashlib.sha256(data).hexdigest(),
                            "active data changed",
                        )
                        if exe:
                            files[stem] = old
                            continue
                else:
                    require(exe and not receipt.exists(), "a recorded grid is missing")
                    data = solver(program, cwd, s, deck(s, k))
                status = verify_grid(s, k, data)
                files[stem] = {
                    **status,
                    "request": request,
                    "raw_sha256": hashlib.sha256(data).hexdigest(),
                }
                if exe:
                    if not path.exists():
                        put_once(path, gzip.compress(data, compresslevel=3, mtime=0))
                    put_once(receipt, (canonical(files[stem]) + "\n").encode())
                require(files[stem] == read(receipt), "recomputed grid verdict differs")
                if i % 15 == 0 or subset:
                    print(stem, status, flush=True)
    if subset:
        return
    total = dict(
        nets=len(files),
        points=sum(r["points"] for r in files.values()),
        labels=sum(r["labels"] for r in files.values()),
        worst_delta=max(r["worst_delta"] for r in files.values()),
    )
    info = dict(
        format="nullbench-active-grids/1",
        lock_id=digest(study),
        engine=engine,
        totals=total,
        files=files,
    )
    require(total["nets"] == 300, "incomplete external validation")
    if exe:
        put_once(cache / "manifest.json", (canonical(info) + "\n").encode())
    require(read(cache / "manifest.json") == info, "active evidence differs")
    print(total, flush=True)
    return info


def export(cache, dest):
    info = read(cache / "manifest.json")
    require(not dest.exists() and not dest.is_symlink(), "use a fresh output path")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "x") as pack:
        for f in [
            "manifest.json",
            "engine.json",
            *(name + ext for name in sorted(info["files"]) for ext in (".json", ".txt.gz")),
        ]:
            put(pack, "active-grids/" + f, (cache / f).read_bytes())
    with zipfile.ZipFile(dest) as pack:
        require(pack.testzip() is None and len(pack.namelist()) == 602, "incomplete companion")
        for name in pack.namelist():
            require(pack.read(name) == (cache / Path(name).name).read_bytes(), "corrupt companion")
    print("Full sweeps", dest, dest.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument(
        "--ngspice", type=Path, help="trusted executable, omit to recheck recorded sweeps"
    )
    parser.add_argument(
        "--sample", type=int, default=0, help="trial size per family, does not publish"
    )
    parser.add_argument(
        "--export", type=Path, help="write optional full-grid companion to a new path"
    )
    args = parser.parse_args()
    data = measure(args.cache, args.ngspice, args.sample)
    if args.export:
        require(not args.sample, "cannot publish trial")
        export(args.cache, args.export)
