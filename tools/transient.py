"""Transient ngspice verification including a loaded source and quantized capture.

No user deck, network access or instrument control. Only validated RLC primitives
are converted to simulation input. See docs/TRANSIENT.md for counting rules.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import os
import shutil
import struct
import subprocess
from pathlib import Path

from nullbench.design import synthesize
from nullbench.model import (
    Tone,
    canonical,
    circuit,
    digest,
    load_case,
    read,
    require,
)
from nullbench.plan import FS, N, acquisition
from nullbench.rp import reduce_record
from nullbench.storage import put_once

HERO = "d0ecc83aa7f77"
FULL = (17696, 18689, 18593)
BASE = Path("output/transient")
CACHE = Path(".work/transients")
SETTING = Path("docs/TRANSIENT.md")


def signature(data):
    return hashlib.sha256(data).hexdigest()


def deck(net, setting):
    circuit(net)
    require(
        not any(node == "nbdrv" for _, a, b, _ in net for node in (a, b)), "source node conflict"
    )
    frequency = setting["hz"]
    step = setting["decimation"] / FS
    begin = setting["settle_s"] + N * step / 2
    end = begin + (N + 1) * step
    maximum = 1 / (512 * frequency)
    require(
        setting["peak_v"] == 0.075 and end < setting["burst_cycles"] / frequency, "invalid gate"
    )
    lines = [
        "Nullbench zero-start transfer",
        f"Vbench nbdrv 0 SIN(0 0.075 {frequency})",
        "Rbench nbdrv in 150",
        "Rmonitor in 0 1meg",
        "Cmonitor in 0 40p",
    ]
    lines.extend(f"{name} {a} {b} {x:.17e}" for name, a, b, x in net)
    lines += [
        ".options reltol=1e-6 abstol=1e-12 vntol=1e-9",
        ".save v(in) v(out)",
        ".control",
        "set noaskquit",
        "set wr_singlescale",
        "set numdgt=14",
        f"tran {step:.16g} {end:.16g} {begin:.16g} {maximum:.16g}",
        "linearize v(in) v(out)",
        "wrdata voltages.txt v(in) v(out)",
        "quit",
        ".endc",
        ".end",
        "",
    ]
    return "\n".join(lines), begin, step


def read_trace(raw, begin, step):
    rows = raw.splitlines()
    require(N <= len(rows) <= N + 4, f"bad transient count {len(rows)}")
    left, right = [], []
    for i, l in enumerate(rows[:N]):
        t, a, b = map(float, l.split())
        require(abs(t - begin - step * i) < step * 1e-4, "resampling mismatch")
        require(math.isfinite(a) and math.isfinite(b), "non-finite transient")
        left.append(round(a * 8192))
        right.append(round(b * 8192))
    require(max(map(abs, left + right)) < 32767, "outside storage range")
    return struct.pack(f"<{2 * N}h", *left, *right)


def fit(data, setting):
    require(len(data) == N * 4, "wrong raw length")
    values = struct.unpack(f"<{N * 2}h", data)
    if max(map(abs, values)) >= 0.94 * 8192:
        return {"status": "rejected", "reason": "clipped"}
    a = [v / 8192 for v in values[:N]]
    b = [v / 8192 for v in values[N:]]
    try:
        z, metrics = reduce_record(a, b, setting, {"ratio_re": 1, "ratio_im": 0})
    except ValueError as e:
        return {"status": "rejected", "reason": str(e)}
    return dict(
        status="ok",
        gain=round(abs(z), 12),
        real=round(z.real, 12),
        imag=round(z.imag, 12),
        **{key: round(v, 12) for key, v in metrics.items()},
    )


def run_single(exe, job, cwd):
    family, variant, net, setting = job
    stimulus, t0, step = deck(net, setting)
    work = Path(cwd)
    file = work / "stimulus.cir"
    output = work / "voltages.txt"
    output.unlink(missing_ok=True)
    file.write_text(stimulus, encoding="ascii")
    env = {"HOME": str(work), "SPICE_SCRIPTS": str(work), "LC_ALL": "C", "PATH": os.defpath}
    result = subprocess.run(
        [str(exe), "-n", "-b", "stimulus.cir"],
        env=env,
        cwd=work,
        timeout=60,
        capture_output=True,
        text=True,
    )
    require(
        not result.returncode
        and not result.stderr.strip()
        and "error:" not in result.stdout.lower()
        and "warning:" not in result.stdout.lower()
        and output.is_file(),
        f"transient solver {family} {variant} {setting['hz']} {result.stderr[:240]} {result.stdout[:380]}",
    )
    data = read_trace(output.read_bytes(), t0, step)
    summary = dict(
        family=family,
        variant=variant,
        hz=setting["hz"],
        deck=signature(stimulus.encode()),
        samples=signature(data),
        measurement=fit(data, setting),
    )
    return summary, data


def tones(family, nominal, robust):
    grouped = {}
    for key, item in nominal["builds"].items():
        if "witness" not in item:
            continue
        w = item["witness"]
        nominal_t = Tone(w["hz"], w["recipe"])
        pair = dict(nominal=nominal_t)
        other = robust["builds"][key].get("witness")
        if other:
            pair["bounded"] = Tone(other["hz"], other["recipe"])
        if family == "ridge" and key == HERO:
            pair["blind"] = Tone(17696, "quick")
        grouped[key] = pair
    return grouped


def families():
    for p in sorted(Path("bench/specs").glob("*/*.json")):
        d = synthesize(read(p))
        spec, ref, nets = load_case(d)
        base = read(Path("results/cases") / p.name)
        bounded = read(Path("output/reserve/cases") / p.name)
        require(digest(d) == base["input_id"] == bounded["input_id"], "wrong fixture")
        yield spec, ref, nets, tones(spec.name, base, bounded)


def jobs():
    for spec, ref, nets, requests in families():
        control = set(spec.legacy)
        for name, options in sorted(requests.items()):
            control.update(options.values())
            by_h = {u.hz: u for u in sorted(set(spec.legacy) | set(options.values()))}
            for h, t in by_h.items():
                yield (spec.name, name, nets[name], acquisition(spec, t))
        for t in {u.hz: u for u in sorted(control)}.values():
            yield (spec.name, "reference", ref, acquisition(spec, t))


def identifier(job):
    family, variant, net, setting = job
    return f"{family}-{variant}-{setting['hz']}"


def full_record(job):
    return job[0] == "ridge" and job[1] == HERO and job[3]["hz"] in FULL


def runtime(exe):
    p = Path(shutil.which(str(exe)) or exe).resolve(strict=True)
    version = subprocess.run([str(p), "-v"], capture_output=True, text=True, check=True, timeout=20)
    lines = version.stdout + version.stderr
    import re

    tag = re.search(r"ngspice-[0-9.]+", lines)
    require(tag, "unexpected simulator")
    return p, dict(
        program=tag[0],
        executable_sha256=signature(p.read_bytes()),
        protocol_sha256=signature(SETTING.read_bytes()),
    )


def chunk(exe, cache, offset, workers):
    p, identity = runtime(exe)
    put_once(cache / "engine.json", (canonical(identity) + "\n").encode())
    temp = cache / f"worker-{offset}"
    temp.mkdir(exist_ok=True, parents=True)
    (temp / "spinit").touch()
    counted = 0
    for i, job in enumerate(jobs()):
        if i % workers != offset:
            continue
        ident = identifier(job)
        dest = cache / (ident + ".json")
        raw = cache / (ident + ".bin")
        request_hash = signature(deck(job[2], job[3])[0].encode())
        if dest.exists():
            old = read(dest)
            require(
                old["request"] == request_hash
                and old["id"] == digest(old["result"])
                and old["result"]["deck"] == request_hash,
                "cache differs",
            )
            if full_record(job):
                require(
                    signature(raw.read_bytes()) == old["result"]["samples"],
                    "retained sample damaged",
                )
        else:
            report, data = run_single(p, job, temp.resolve())
            if full_record(job):
                put_once(raw, data)
            put_once(
                dest,
                (
                    canonical(dict(id=digest(report), request=request_hash, result=report)) + "\n"
                ).encode(),
            )
        counted += 1
        if counted % 40 == 0:
            print(offset, counted, ident, flush=True)
    print("Finished", offset, counted, flush=True)


def solve_all(exe, cache, workers):
    require(1 <= workers <= 6, "choose one to six simulator workers")
    p, identity = runtime(exe)
    put_once(cache / "engine.json", (canonical(identity) + "\n").encode())
    if workers == 1:
        return chunk(p, cache, 0, 1)
    import sys

    procs = []
    try:
        for j in range(workers):
            procs.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-u",
                        "-B",
                        "-m",
                        "tools.transient",
                        "--ngspice",
                        str(p),
                        "--cache",
                        str(cache),
                        "--workers",
                        str(workers),
                        "--part",
                        str(j),
                    ]
                )
            )
        complete = [proc.wait() for proc in procs]
        require(not any(complete), "partial simulator run, check each worker")
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=15)


if __name__ == "__main__":
    q = argparse.ArgumentParser(description=__doc__)
    q.add_argument("--ngspice", required=True)
    q.add_argument("--cache", type=Path, default=CACHE)
    q.add_argument("--workers", type=int, default=3)
    q.add_argument("--part", type=int, help=argparse.SUPPRESS)
    args = q.parse_args()
    if args.part is not None:
        require(0 <= args.part < args.workers, "bad part")
        chunk(args.ngspice, args.cache, args.part, args.workers)
    else:
        solve_all(args.ngspice, args.cache, args.workers)
