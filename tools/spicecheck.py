"""Round-trip every qualifying finding through ngspice, without loading user decks."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from nullbench.design import synthesize
from nullbench.model import (
    Tone,
    canonical,
    decision,
    decode,
    digest,
    load_case,
    read,
    require,
    save,
    spice,
    voltage,
)


def checks(data, report):
    s, ref, nets = load_case(data)
    require(report["input_id"] == digest(data), "report out of date")
    common = set(s.legacy) | {Tone(**t) for t in report["suite"]["added"]}
    controls = set(common)
    for name, net in sorted(nets.items()):
        item = report["builds"][name]
        tones = set(common)
        if "witness" in item:
            t = Tone(item["witness"]["hz"], item["witness"]["recipe"])
            tones.add(t)
            controls.add(t)
        yield name, net, sorted(tones)
    yield "reference", ref, sorted(controls)


def run_deck(exe, cwd, env, deck):
    (cwd / "run.cir").write_text(deck)
    r = subprocess.run(
        [exe, "-n", "-b", "run.cir"],
        cwd=cwd,
        env=env,
        capture_output=True,
        timeout=15,
        text=True,
        check=True,
    )
    text = r.stdout
    require(
        not r.stderr.strip() and not re.search(r"\b(error|fatal|aborted|warning):", text, re.I),
        "ngspice diagnostics " + r.stderr[:300] + text[:100],
    )
    return text


def parse_output(raw):
    freq = [float(x) for x in re.findall(r"(?m)^frequency\s*=\s*([^,\s]+)", raw)]
    gain = [float(x) for x in re.findall(r"(?m)^vm\(out\)\s*=\s*(\S+)", raw)]
    require(
        len(freq) == len(gain)
        and len(set(freq)) == len(freq)
        and all(h.is_integer() for h in freq),
        "malformed Spice result",
    )
    return {int(f): v for f, v in zip(freq, gain)}


def check(out, exe=None, source=None):
    replay = exe is None
    if replay:
        require(source is not None, "missing ngspice logs")
        with gzip.open(source / "ngspice.jsonl.gz", "rt") as f:
            head = decode(f.readline())
            items = [decode(line) for line in f]
        logs = {(x["family"], x["name"]): x for x in items}
        require(len(logs) == len(items), "duplicate log")
    else:
        exe = Path(shutil.which(exe) or exe).resolve(strict=True)
        version = subprocess.run(
            [str(exe), "-v"], capture_output=True, check=True, text=True, timeout=10
        )
        match = re.search(r"ngspice-[0-9.]+", version.stdout + version.stderr)
        require(match, "expected ngspice executable")
        head = {
            "program": match.group(),
            "executable_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
        }
        logs = {}
    families = {}
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as tmp:
        cwd = Path(tmp).resolve()
        (cwd / "spinit").touch()
        env = {"HOME": str(cwd), "LC_ALL": "C", "SPICE_SCRIPTS": str(cwd), "PATH": os.defpath}
        for f in sorted(Path("bench/specs").glob("*/*.json")):
            data = synthesize(read(f))
            s, _, nets = load_case(data)
            report = read(out / "cases" / f.name)
            delta = 0.0
            points = matches = 0
            for name, net, tones in checks(data, report):
                key = (s.name, name)
                deck = spice(net, tones)
                if replay:
                    entry = logs.pop(key)
                    require(deck == entry["deck"], "deck changed")
                    raw = entry["stdout"]
                else:
                    raw = run_deck(str(exe), cwd, env, deck)
                    logs[key] = dict(family=s.name, name=name, deck=deck, stdout=raw)
                gains = parse_output(raw)
                require(sorted(gains) == sorted({t.hz for t in tones}), "tone list mismatch")
                points += len(gains)
                item = report["builds"].get(name)
                for t in tones:
                    v = gains[t.hz]
                    expected = abs(voltage(net, t.hz))
                    require(
                        math.isfinite(v) and abs(v - expected) < 1e-7, "ngspice transfer mismatch"
                    )
                    delta = max(delta, abs(v - expected))
                    b = s.band(t.hz)
                    r = s.recipe(t.recipe)
                    status = decision(b, v, r.guard)
                    if name == "reference":
                        require(status == "pass", "control failed in ngspice")
                        continue
                    if t in s.legacy:
                        old = item["legacy"][s.legacy.index(t)]
                        require(
                            status == old["verdict"] and abs(v - old["gain"]) < 1e-7,
                            "legacy mismatch",
                        )
                    w = item.get("witness", {})
                    if (t.hz, t.recipe) == (w.get("hz"), w.get("recipe")):
                        require(
                            status == "fail" and abs(v - w["gain"]) < 1e-7,
                            "ngspice did not confirm the model violation",
                        )
                        matches += 1
                    if t.to_dict() in item.get("caught_by", []):
                        require(status == "fail", "suite ineffective in ngspice")
            require(
                matches == sum("witness" in x for x in report["builds"].values()), "missing witness"
            )
            families[s.name] = dict(
                tones=points, counterexamples=matches, max_abs_error=delta, decks=len(nets) + 1
            )
            print(s.name, matches, points, delta, flush=True)
    if replay:
        require(not logs, "extraneous simulation log")
    else:
        with gzip.GzipFile(filename=str(out / "ngspice.jsonl.gz"), mode="wb", mtime=0) as f:
            for row in [head, *logs.values()]:
                f.write((canonical(row) + "\n").encode())
    summary = {
        **head,
        "cases": families,
        "max_abs_error": max(x["max_abs_error"] for x in families.values()),
    }
    for field in ("tones", "counterexamples", "decks"):
        summary[field] = sum(x[field] for x in families.values())
    save(out / "ngspice-summary.json", summary)
    print(summary["counterexamples"], "ngspice confirmations", summary["tones"], "AC points")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("results"))
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--ngspice")
    g.add_argument("--replay", type=Path)
    args = p.parse_args()
    check(args.out, args.ngspice, args.replay)
