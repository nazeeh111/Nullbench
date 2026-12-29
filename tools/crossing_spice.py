"""Read or produce ngspice grids for the two published low-pass screens."""

from __future__ import annotations

import argparse
import hashlib
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from nullbench.model import canonical, circuit, digest, read, require
from nullbench.storage import put_once
from tools.crossing import ROOT, RULES, axis, screen, transfer, verify_locked
from tools.weaver_check import replay as original_weaver

NAMES = ("reference", "candidate")


def source(net, card, name):
    circuit(net)
    terminals = {"in": "VIN", "out": "VOUT"}
    lines = ["Nullbench bandwidth recheck", "VTEST VIN 0 DC 0 AC 1"]
    lines += [f"{id_} {terminals.get(u, u)} {terminals.get(v, v)} {x:.17e}" for id_, u, v, x in net]
    lines += [
        ".save v(VIN) v(VOUT)",
        ".control",
        "set noaskquit",
        "set filetype=ascii",
        "set numdgt=15",
        "ac " + card,
        f"write {name}.raw v(VIN) v(VOUT)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    return "\n".join(lines)


def decks(result):
    candidate = result["records"][result["selected"]]
    for name in NAMES:
        net = result["detail"][name]["circuit"]
        for mode in ("weaver", "circuitci", "nominal", "bounded", "zoom"):
            key = name + "-" + mode
            if mode in RULES:
                x = RULES[mode]
                command = f"dec {x['points']} {x['lo']} {x['hi']}"
            elif mode == "zoom":
                first = result["detail"][name]["first"]
                low = int(min(v["lo_hz"] for v in first.values())) - 2
                high = math.ceil(max(v["hi_hz"] for v in first.values())) + 2
                command = f"lin {100 * (high - low) + 1} {low} {high}"
            else:
                h = candidate[mode]["hz"]
                command = f"lin 1 {h} {h}"
            yield key, source(net, command, key)


def waves(raw):
    """Parse three complex vectors of the strict ASCII output independently."""
    header, data = raw.split("Values:\n", 1)
    require("Flags: complex" in header and "No. Variables: 3" in header, "expected AC phasors")
    require(
        re.findall(r"(?m)^\s*\d+\s+([^\s]+)\s+(?:frequency|voltage)", header)
        == ["frequency", "v(vin)", "v(vout)"],
        "wrong vectors",
    )
    length = re.findall(r"(?m)^No\. Points:\s*([0-9]+)\s*$", header)
    require(len(length) == 1 and 1 <= int(length[0]) <= 1_000_000, "bad count")
    count = int(length[0])
    groups = data.split()
    require(len(groups) == count * 4, "record length changed")
    points = []
    for i in range(0, len(groups), 4):
        require(int(groups[i]) == i // 4, "point index changed")
        require(all(t.count(",") == 1 for t in groups[i + 1 : i + 4]), "invalid complex tokens")
        x, y, z = (complex(*map(float, t.split(","))) for t in groups[i + 1 : i + 4])
        require(
            x.imag == 0
            and math.isfinite(x.real)
            and x.real > (points[-1][0] if points else 0)
            and abs(y - 1) < 1e-10
            and math.isfinite(abs(z)),
            "invalid phasor",
        )
        points.append((x.real, z / y))
    return points


def run(d, root, exe):
    program = Path(shutil.which(str(exe)) or exe).resolve(strict=True)
    for key, deck in decks(d):
        put_once(root / (key + ".cir"), deck.encode())
        saved = root / (key + ".raw")
        if saved.exists():
            waves(saved.read_text())
            continue
        Path(".work").mkdir(exist_ok=True)
        with TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as name:
            cwd = Path(name).resolve()
            (cwd / "spinit").touch()
            (cwd / "run.cir").write_text(deck)
            r = subprocess.run(
                [str(program), "-n", "-b", "run.cir"],
                cwd=cwd,
                env={
                    "HOME": str(cwd),
                    "SPICE_SCRIPTS": str(cwd),
                    "LC_ALL": "C",
                    "PATH": os.defpath,
                },
                capture_output=True,
                text=True,
                timeout=30,
            )
            require(
                r.returncode == 0
                and not r.stderr.strip()
                and not re.search(r"error:|warning:", r.stdout, re.I),
                f"{key} {r.stderr[:210]} {r.stdout[-112:]}",
            )
            raw = (cwd / (key + ".raw")).read_bytes()
            waves(raw.decode("ascii"))
            put_once(saved, raw)
    version = subprocess.run(
        [str(program), "-v"], text=True, capture_output=True, check=True, timeout=15
    )
    program_id = re.search(r"ngspice-[0-9.]+", version.stdout + version.stderr)[0]
    put_once(
        root / "engine.json",
        (
            canonical(
                dict(program=program_id, sha256=hashlib.sha256(program.read_bytes()).hexdigest())
            )
            + "\n"
        ).encode(),
    )


def audit(d, root):
    require(verify_locked()["protocol"] == d["protocol"], "wrong search protocol")
    picked = d["records"][d["selected"]]
    samples = {}
    largest = 0
    files = {}
    for tag, deck in decks(d):
        require((root / (tag + ".cir")).read_text() == deck, "deck differs")
        raw = (root / (tag + ".raw")).read_bytes()
        q = waves(raw.decode("ascii"))
        name, which = tag.split("-")
        p = None if name == "reference" else picked["parameters"]
        difference = max(abs(z - transfer(p, h)) for h, z in q)
        require(difference < 1e-7, f"independent voltage disagreement {tag}")
        largest = max(difference, largest)
        files[tag] = dict(
            raw_sha256=hashlib.sha256(raw).hexdigest(),
            deck_sha256=hashlib.sha256(deck.encode()).hexdigest(),
            rows=len(q),
        )
        samples[tag] = q
        if which in RULES:
            grid = axis(RULES[which])
            require(
                len(q) == len(grid)
                and all(math.isclose(h, x, rel_tol=1e-10) for (h, _), x in zip(q, grid)),
                "sweep changed",
            )
        elif which == "zoom":
            require(
                len(q) >= 401 and all(abs(y[0] - x[0] - 0.01) < 1e-8 for x, y in zip(q, q[1:])),
                "wrong dense axis",
            )
        else:
            require(
                len(q) == 1 and math.isclose(q[0][0], picked[which]["hz"], abs_tol=1e-9),
                "wrong new probe",
            )
    verdict = {}
    for name in NAMES:
        verdict[name] = {}
        for rule in RULES:
            original = samples[f"{name}-{rule}"]
            before = screen(rule, original)
            require(before["passed"], "pre-existing screen failed")
            target = d["detail"][name]["first"][rule]
            fine = samples[f"{name}-zoom"]
            found = next(
                (a[0], b[0])
                for a, b in zip(fine, fine[1:])
                if abs(a[1]) > target["threshold"] >= abs(b[1])
            )
            require(
                found[0] - 1e-8 <= target["lo_hz"] <= target["hi_hz"] <= found[1] + 1e-8,
                "dense sweep disagrees",
            )
            amended = {}
            for test in ("nominal", "bounded"):
                v = samples[f"{name}-{test}"]
                value = screen(rule, sorted(original + v, key=lambda x: x[0]))
                require(value["passed"] == (name == "reference"), "failed amended decision")
                amended[test] = value
            verdict[name][rule] = dict(
                original=before, zoom=[round(x, 2) for x in found], after=amended
            )
    return dict(
        format="nullbench-crossing-audit/1",
        study_id=digest(d),
        files=files,
        engine=read(root / "engine.json"),
        outcomes=verdict,
        worst_absolute_complex_delta=round(largest, 15),
    )


def upstream_matches(report, weaver):
    for case in NAMES:
        records = report["outcomes"][case]["weaver"]
        for key in ("original", "nominal", "bounded"):
            ours = records["original"] if key == "original" else records["after"][key]
            original = weaver["outcomes"][case][key]
            require(
                ours["crossing_hz"] == original["hz"]
                and original["checks"]["bandwidth_hz_max"] == "passed"
                and original["checks"]["bandwidth_hz_min"]
                == ("passed" if ours["passed"] else "failed"),
                "upstream comparator disagrees",
            )


def run_all(root=ROOT, exe=None, weaver=None, check=False):
    data = read(root / "study.json")
    if exe:
        run(data, root, exe)
    report = audit(data, root)
    if weaver:
        result = original_weaver(weaver, root)
        upstream_matches(report, result)
        if not check:
            put_once(root / "weaver-replay.json", (canonical(result) + "\n").encode())
        require(read(root / "weaver-replay.json") == result, "upstream numerical readback mismatch")
    if (root / "weaver-replay.json").exists():
        upstream_matches(report, read(root / "weaver-replay.json"))
    if not check:
        put_once(root / "audit.json", (canonical(report) + "\n").encode())
    cached = read(root / "audit.json")
    require(cached == report, "crossing evidence changed")
    return report


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--out", type=Path, default=ROOT)
    a.add_argument("--ngspice", type=Path)
    a.add_argument("--weaver", type=Path)
    a.add_argument("--check", action="store_true")
    args = a.parse_args()
    proof = run_all(args.out, args.ngspice, args.weaver, args.check)
    print(proof["outcomes"], proof["worst_absolute_complex_delta"])
