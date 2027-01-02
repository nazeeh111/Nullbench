"""Build the standalone Fieldcheck viewer entirely from derived public decisions."""

from __future__ import annotations

from pathlib import Path

from nullbench.model import canonical, digest, read, require
from tools.field_monitor import example, request
from tools.field_pair import GRID
from tools.field_report import cell_lab, record
from tools.field_results import LAST, menus, pins
from tools.field_source import ROOT, encode, publish


def recipes():
    r = read(ROOT / "report.json")
    pilot = record("pair", "pilot")
    initial = record("ims", "watch")["result"]
    witness = initial["trials"][initial["confirmed"]["trial"]]
    probe = witness["probe"]
    return dict(
        format="nullbench-field-plan/1",
        armed=False,
        source=digest(r),
        mode="offline-acquisition-review",
        writes=[],
        references=dict(
            inspections=read("bench/field-inspections.json"),
            battery="https://data.nasa.gov/dataset/li-ion-battery-aging-datasets",
            impedance="https://github.com/rolston-lab-asu/LIB-EIS-ML/tree/6cfa69a89673fa9f23cb384a396a167fea0c1a37",
            field="https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data",
        ),
        confirmations_required=True,
        link=record("adc", "link")["review"]["regression"],
        gate=record("timing", "discovery")["plan"],
        motion=record("contrast", "discovery")["plan"],
        shared_current_masks=menus(),
        impedance=request(pilot["plans"]["fast"]),
        alternate_impedance=pilot["plans"]["separation"],
        voltage=dict(
            criterion="strict optimistic charge bound at first guarded low sample",
            counter="sample index from record start",
            endpoint_uv=2700000,
            guard_uv=5000,
            load_bound_percent=105,
            clock_ppm=500,
            current_error_ua=20000,
            requires=[
                "independently enforced load envelope",
                "reviewed charge and discharge records",
                "complete early checks",
            ],
            action="hold if any precondition fails",
            contact="read-only",
        ),
        bearing=dict(
            sample_rate_hz=20480,
            clock="assumed archival",
            channels=4,
            carrier_hz=[3200, 6800],
            prefix_samples=20480 * witness["ms"] // 1000,
            frequency_millihz=probe["hz_milli"],
            position=probe["channel"],
            threshold_db=6,
            min_lines=4,
            min_extra_lines=2,
            attempts=3,
            required=2,
        ),
        positions=dict(
            calibration=record("twin", "discovery")["decisions"]["calibration"],
            description="Archive-specific variance references. Establish new reference measurements for a new stand.",
            sample_rate_hz=20480,
            ordered_channels=[
                "target",
                "control 1",
                "control 2",
                "orthogonal target",
                "orthogonal control 1",
                "orthogonal control 2",
            ],
            plans=r["ims"]["locations"],
        ),
        exclusions=[
            "no device address",
            "no output-enable commands",
            "no battery cycling",
            "no excitation level is prescribed",
            "no automatic clearance on a negative alarm",
        ],
    )


def payload():
    from tools.field_review import INDEX, SUPPLEMENT, index, witnesses

    publish(INDEX, index(), True)
    publish(SUPPLEMENT, witnesses(), True)
    extension = read(LAST)
    require(extension["inputs"] == pins(), "different physical studies")
    r = read(ROOT / "report.json")
    early = record("ims", "watch")["result"]
    call = early["trials"][early["confirmed"]["trial"]]
    channel = call["probe"]["channel"] - 1
    normal = early["calibration"][channel]["rms_micro"]
    cases = read(ROOT / "episodes.json")["series"]
    curves = record("cell", "budget")["curves"]
    tests = cell_lab()
    extra = {(b["cell"], b["first"]): b for b in record("cell", "portfolio")["blocks"]}
    charges = {
        (u["cell"], c["first"]): c
        for u in record("cell", "endpoint")["cohort"]
        for c in u["blocks"]
    }
    for cell in tests:
        for b in cell["trials"]:
            if "mask" in b:
                b["curve"] = curves[cell["unit"]][str(b["first"])]
                k = (cell["unit"], b["first"])
                b["both"] = charges[k]["pair"]
                b["coupled"] = extra[k]["offers"]
    price = record("pair", "frontier")["menu"]
    mini = [
        [
            v["us"][0] / v["us"][1] / 1000,
            v["slack"] / GRID[v["high"]] / 1000,
            v["high"],
            v["low"],
        ]
        for v in price
    ]
    checkpoints = record("twin")["checks"] + record("reserve")["checks"]
    return dict(
        format="nullbench-field-lab/1",
        report=r,
        receipt=digest(r),
        report_text=encode(r).decode(),
        extension=extension,
        decoder=Path("instruments/field_decoder.cpp").read_text(encoding="ascii"),
        link=record("adc", "link"),
        analog=record("adc"),
        gates=dict(
            first=record("timing", "discovery"),
            second=record("timing"),
            contrast=record("contrast", "discovery"),
            extension=record("contrast", "extension"),
            control=record("contrast"),
        ),
        spectra={s["cell"]: [row[:2] for row in s["margins"]] for s in cases},
        prices=mini,
        cells=tests,
        tests=recipes(),
        witness=call,
        axes=checkpoints,
        trend=[[v["index"], round(v["rms_micro"][channel] / normal, 4)] for v in early["records"]],
        fixture={k: v.decode() for k, v in example().items()},
    )


def safe_js(x):
    if isinstance(x, int) and abs(x) > 9007199254740991:
        return str(x)
    if isinstance(x, dict):
        return {k: safe_js(v) for k, v in x.items()}
    if isinstance(x, list):
        return [safe_js(v) for v in x]
    return x


def render():
    text = (
        canonical(safe_js(payload()))
        .replace("<", r"\u003c")
        .replace("&", r"\u0026")
        .replace(">", r"\u003e")
    )

    def asset(ext):
        return Path("studio/fieldcheck." + ext).read_text(encoding="utf-8")

    page = asset("html")
    for key, value in (("CSS", asset("css")), ("DATA", text), ("JS", asset("js"))):
        marker = "{{" + key + "}}"
        require(page.count(marker) == 1, "missing template component")
        page = page.replace(marker, value)
    require(page.count("<script") == 2 and "connect-src 'none'" in page, "unexpected viewer")
    return page.encode()
