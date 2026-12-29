"""Publish a follow-up case where the finite trace changes the nominal verdict."""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from nullbench.model import canonical, read, require
from nullbench.rp import same_reduction
from nullbench.storage import put_once
from tools.transient import (
    BASE,
    deck,
    families,
    fit,
    identifier,
    jobs,
    run_single,
    runtime,
    signature,
)
from tools.transient_report import load, state

EXAMPLE = "d2e5778f637d2"


def example_jobs():
    spec, _, _, choices = next(v for v in families() if v[0].name == "ridge")
    wanted = choices[EXAMPLE]
    lookup = {t.hz: t for t in (*spec.legacy, *wanted.values())}
    for job in jobs():
        name, key, net, stim = job
        if name == "ridge" and key in (EXAMPLE, "reference") and stim["hz"] in lookup:
            yield spec, job, lookup[stim["hz"]]


def replay(base=BASE, exe=None):
    engine, store, _ = load(base)
    folder = base / "example"
    summary = read(base / "summary.json")
    paired = summary["cases"]["ridge"][EXAMPLE]
    require(
        paired["probes"]["nominal"]["outcome"] == "uncertain"
        and paired["probes"]["bounded"]["outcome"] == "verified",
        "wrong example",
    )
    results = []
    if exe:
        program, new_engine = runtime(exe)
        require(new_engine == engine, "replay requires the matching simulator and protocol")
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as temp:
        work = Path(temp).resolve()
        (work / "spinit").touch()
        for spec, job, tone in example_jobs():
            name = identifier(job)
            target = folder / (name + ".bin")
            expected = store[name]
            if exe and not target.exists():
                result, data = run_single(program, job, work)
                require(
                    same_reduction(expected, result), "independent transient rerun did not match"
                )
                put_once(target, data)
            data = target.read_bytes()
            require(
                signature(data) == expected["samples"]
                and expected["deck"] == signature(deck(job[2], job[3])[0].encode()),
                "unmatched raw data",
            )
            r = fit(data, job[-1])
            require(
                same_reduction(r, expected["measurement"]) and r["status"] == "ok",
                "reduction changed",
            )
            results.append(
                dict(
                    name=name,
                    setting=tone.to_dict(),
                    checksum=signature(data),
                    role=job[1],
                    gain=expected["measurement"]["gain"],
                    after=state(spec, tone, expected),
                )
            )
    require(
        len(results) == 12 and sum(row["after"] == "pass" for row in results) == 10,
        "prerequisites changed",
    )
    report = dict(
        format="nullbench-recovery/1",
        source="synthetic transient follow-up",
        design=EXAMPLE,
        paired=paired,
        records=results,
        parent=summary["records_id"],
    )
    if exe:
        put_once(folder / "index.json", (canonical(report) + "\n").encode())
    require(report == read(folder / "index.json"), "example mismatch")
    return report


def independent(base=BASE):
    import numpy as np

    # Check the sine fit by SVD, including a constant and incomplete cycles.
    from nullbench.plan import FS, N

    _, records, retained = load(base)
    buffers = {**retained, **{p.stem: p.read_bytes() for p in (base / "example").glob("*.bin")}}
    largest = 0
    count = 0
    for job in jobs():
        key = identifier(job)
        if key not in buffers:
            continue
        p = job[-1]
        v = np.frombuffer(buffers[key], dtype="<i2").reshape(2, N).T / 8192
        theta = np.arange(N) * (2 * np.pi * p["hz"] * p["decimation"] / FS)
        basis = np.column_stack((np.cos(theta), np.sin(theta), np.ones(N)))
        a, b, c = np.linalg.lstsq(basis, v, rcond=None)[0]
        z = (a[1] - 1j * b[1]) / (a[0] - 1j * b[0])
        target = records[key]["measurement"]
        err = abs(z - complex(target["real"], target["imag"]))
        require(err < 2e-11, "independent fit disagrees")
        largest = max(largest, err)
        count += 1
    require(count == 15, "missing buffer sets")
    print("Independent fits", count, "largest complex error", largest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=BASE)
    parser.add_argument("--ngspice", type=Path)
    parser.add_argument("--independent", action="store_true")
    a = parser.parse_args()
    print(replay(a.base, a.ngspice)["paired"])
    if a.independent:
        independent(a.base)
