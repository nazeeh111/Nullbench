"""Read a portable phasor trace or a passive reference plus a small CSV.

The interchange has no simulator directives, file includes, device addresses,
output paths, credentials or execution options. The measurement radius is an
external calibration claim, not a fit parameter.
"""

from __future__ import annotations

import csv
import io
import re
from copy import deepcopy
from pathlib import Path

from nullbench import netlist
from nullbench.model import Spec, Tone, canonical, decode, digest, number, require
from nullbench.rp import inspect_capture
from nullbench.search import binding
from nullbench.storage import put_once
from tools.next_probe import DEFAULT, VERSION, context

FIELDS = ("hz", "recipe", "real", "imag", "radius")
CSV_LIMIT = 64000
FORMAT = "nullbench-trace-input/1"


def read_text(path, limit=CSV_LIMIT):
    path = Path(path)
    require(
        not path.is_symlink() and path.is_file() and path.stat().st_size <= limit,
        f"expected a regular file of at most {limit} bytes at {path}",
    )
    return path.read_text(encoding="utf-8-sig")


def parse_csv(content, fields=FIELDS, *, max_rows=80):
    require(len(content) <= CSV_LIMIT and "\x00" not in content, "invalid or oversized CSV")
    table = csv.reader(io.StringIO(content, newline=""), strict=True)
    head = next(table, None)
    require(head == list(fields), "expected CSV header " + ",".join(fields))
    result = []
    for i, fields_in in enumerate(table, 2):
        if not fields_in:
            continue
        require(
            len(fields_in) == len(fields) and len(result) < max_rows,
            f"wrong width or too many rows at line {i}",
        )
        item = {}
        for k, x in zip(fields, fields_in, strict=True):
            v = x.strip()
            if k == "recipe":
                require(re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", v), f"bad recipe on line {i}")
                item[k] = v
            elif k == "hz":
                require(re.fullmatch(r"[1-9][0-9]{0,5}", v), f"expected integer Hz on line {i}")
                item[k] = int(v)
            else:
                require(
                    re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", v)
                    and len(v) <= 48,
                    f"expected a finite number in {k} on line {i}",
                )
                item[k] = number(float(v), -1e10, 1e10)
        result.append(item)
    require(result, "expected readings after the header")
    return result


def as_csv(rows, fields=FIELDS):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def settings(rows, bands):
    """A convenience profile for a portable example. Every supplied row is installed."""
    require(bands, "add '* band LO_HZ HI_HZ MIN_GAIN MAX_GAIN' to your deck or supply spec.json")
    return dict(
        name="trace",
        title="Passive transfer",
        bands=bands,
        recipes=[
            dict(name="quick", guard=0.012, records=2),
            dict(name="fine", guard=0.004, records=6),
        ],
        legacy=[dict(hz=q["hz"], recipe=q["recipe"]) for q in rows],
        settle_cycles=80,
        fixed_us=20000,
        transfer_us=30000,
    )


def assemble(deck, table, spec=None, prior=None, domain=None, mode="either", source_hz=0):
    ref = netlist.parse(deck)
    rows = parse_csv(table)
    bands = []
    for line in deck.splitlines():
        w = line.strip().lower().split()
        if w[:2] == ["*", "band"]:
            require(
                len(w) == 6 and w[2].isdigit() and w[3].isdigit(),
                "use '* band LO_HZ HI_HZ MIN_GAIN MAX_GAIN'",
            )
            bands.append(
                dict(
                    label="band" + str(len(bands) + 1),
                    lo=int(w[2]),
                    hi=int(w[3]),
                    minimum=float(w[4]),
                    maximum=float(w[5]),
                )
            )
    if spec is None:
        spec = settings(rows, bands)
    elif bands:
        require(
            [{**b, "label": "band" + str(i)} for i, b in enumerate(spec["bands"], 1)] == bands,
            "band comments and spec.json disagree",
        )
    s = Spec.parse(spec)
    if prior is None:
        prior = dict(
            format="nullbench-suite/1", binding=binding(s, ref), legacy=spec["legacy"], added=[]
        )
    data = dict(
        format=VERSION,
        spec=spec,
        reference=ref,
        readings=rows,
        domain=deepcopy(DEFAULT) if domain is None else domain,
        mode=mode,
        source_hz=source_hz,
        prior=prior,
    )
    context(data)
    return data


def load(path):
    path = Path(path)
    require(not path.is_symlink(), "expected a regular input")
    if path.is_dir():

        def optional(name, default=None):
            file = path / name
            return decode(read_text(file)) if file.exists() or file.is_symlink() else default

        require(
            not (path / "trace.json").exists(),
            "choose trace.json explicitly instead of a results folder",
        )
        control = optional("options.json", {})
        require(
            isinstance(control, dict) and set(control) <= {"mode", "source_hz", "domain"},
            "unknown options",
        )
        return assemble(
            read_text(path / "reference.cir"),
            read_text(path / "readings.csv"),
            optional("spec.json"),
            optional("prior.json"),
            **control,
        )
    data = decode(read_text(path, 256000))
    context(data)
    return data


def template():
    from tools.trace_cases import demo

    sample = demo()
    bands = [
        f"* band {b['lo']} {b['hi']} {b['minimum']} {b['maximum']}" for b in sample["spec"]["bands"]
    ]
    deck = [
        "* Fault-free loaded transfer. All eight rows are installed checks.",
        *bands,
        "Vin in 0 AC 1",
        *[" ".join(map(str, x)) for x in sample["reference"]],
        ".end",
        "",
    ]
    return {"reference.cir": "\n".join(deck), "readings.csv": as_csv(sample["readings"])}


def write_files(root, files):
    """Preflight every member and repair only missing files from an identical build."""
    root = Path(root)
    require(
        not root.is_symlink() and (not root.exists() or root.is_dir()), "invalid output directory"
    )
    require(
        all(
            re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}", name) and type(content) is bytes
            for name, content in files.items()
        ),
        "invalid member",
    )
    if root.is_dir():
        for item in root.iterdir():
            require(
                item.name in files
                and not item.is_symlink()
                and item.is_file()
                and item.stat().st_size == len(files[item.name])
                and item.read_bytes() == files[item.name],
                f"existing output differs at {item.name}. Choose an empty output directory",
            )
    for name, content in files.items():
        put_once(root / name, content)
    require(all((root / name).read_bytes() == body for name, body in files.items()), "write failed")


def json_bytes(data):
    return (canonical(data) + "\n").encode()


def recommended(report):
    if not report["action"]:
        return []
    tests = report.get("fixed", {}).get("tests") or [report["action"]]
    return [Tone(r["hz"], r["recipe"]) for r in tests]


def append(data, report, added):
    require(
        report["input_id"] == digest(data) and report["role"] != "retest",
        "not an active recommendation",
    )
    tests = recommended(report)
    require(
        0 < len(added) <= len(tests)
        and [Tone(r["hz"], r["recipe"]) for r in added] == tests[: len(added)],
        "supply only the next proposed measurement or an ordered prefix",
    )
    updated = deepcopy(data)
    updated["readings"].extend(added)
    context(updated)
    return updated


def capture_rows(folder, expected, *, role="dut"):
    """Re-reduce recorded channels and return only the measured ratios. Never connect."""
    for fn in ("intent.json", "result.json", "traffic.json.gz"):
        f = Path(folder) / fn
        require(f.is_file() and not f.is_symlink(), "missing capture member")
    marker, result = inspect_capture(folder)
    require(
        marker["profile"]["role"] == role and digest(marker["plan"]) == digest(expected),
        "wrong capture role or instrument plan",
    )
    out = []
    for x in result["derived"]["readings"]:
        out.append(dict(**x["tone"], real=x["real"], imag=x["imag"], radius=x["guard"]))
    require(
        [Tone(r["hz"], r["recipe"]) for r in out]
        == [Tone(r["hz"], r["recipe"]) for r in expected["fixed"]],
        "unexpected acquisition settings",
    )
    return out, marker["source"]


def collection_tones(data, report):
    """Reacquire earlier exploratory settings, but keep them out of a confirmation."""
    _, _, installed, rows, _ = context(data)
    base = list(installed) if report["role"] == "retest" else [t for t, *_ in rows]
    return base + recommended(report)


def from_capture(data, report, plans, folders):
    """A fresh run replaces the original readings instead of mixing two sessions."""
    require(
        len(plans) == len(folders) == 1,
        "capture import requires a single complete plan. Replay batches separately",
    )
    require(report["input_id"] == digest(data) and report["action"], "no active recommendation")
    expected = collection_tones(data, report)
    rows, source = capture_rows(folders[0], plans[0])
    require(
        [Tone(r["hz"], r["recipe"]) for r in rows] == expected,
        "capture omits installed or proposed checks",
    )
    updated = deepcopy(data)
    updated["readings"] = rows
    context(updated)
    return updated, source
