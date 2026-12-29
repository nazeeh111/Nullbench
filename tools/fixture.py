"""A two-layer, through-hole test coupon and equivalent point-to-point wiring map.

Coordinates below are counted in 2.54 mm units from the top left of the board.
All exports come from one placement, preserved in the assembly file.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import uuid
import zipfile
from pathlib import Path

from nullbench.model import read, require
from nullbench.storage import put, put_once

ROOT = Path("instruments/fixture")
PITCH = 2.54
WIDTH = 24
HEIGHT = 15
NETS = {"0": 1, "in": 2, "out": 3, "n1": 4, "n2": 5}
NET_NAMES = {"0": "GND", "in": "IN", "out": "OUT", "n1": "N1", "n2": "N2"}
PARTS = {
    "J1": ("DRIVE", (2, 4), (2, 5)),
    "J2": ("CH1", (4, 4), (4, 5)),
    "J3": ("CH2", (22, 4), (22, 5)),
    "R1": ("33R", (6, 4), (10, 4)),
    "L1": ("10mH", (12, 4), (12, 6)),
    "C1": ("SELECT", (12, 9), (14, 9)),
    "R3": ("TRIM_ESR", (16, 9), (16, 13)),
    "R2": ("22k", (19, 4), (19, 8)),
}
# A joint at an unoccupied grid site is only a branch in the copper.
RUNS = [
    ("in", [(2, 4), (4, 4), (6, 4)]),
    ("out", [(10, 4), (12, 4), (19, 4), (22, 4)]),
    ("n1", [(12, 6), (12, 9)]),
    ("n2", [(14, 9), (16, 9)]),
    ("0", [(2, 5), (2, 13), (4, 13), (16, 13), (19, 13), (22, 13), (22, 5)]),
    ("0", [(4, 5), (4, 13)]),
    ("0", [(19, 8), (19, 13)]),
]
LINKS = [
    ("J1.1", "J2.1"),
    ("J2.1", "R1.1"),
    ("R1.2", "L1.1"),
    ("L1.1", "R2.1"),
    ("R2.1", "J3.1"),
    ("L1.2", "C1.1"),
    ("C1.2", "R3.1"),
    ("J1.2", "J2.2"),
    ("J2.2", "R3.2"),
    ("R3.2", "R2.2"),
    ("R2.2", "J3.2"),
]
LABELS = {
    "J1": (2, 2.5),
    "J2": (4, 2.5),
    "J3": (22, 2.5),
    "R1": (8, 2.5),
    "L1": (12, 2.5),
    "R2": (19, 2.5),
    "R3": (17.5, 11),
    "C1": (13, 7.7),
}
# Straight, stroke-based marks keep the legend independent of installed fonts.
GLYPHS = {
    "J": "0020/10140403",
    "R": "0400202202/0224",
    "L": "000424",
    "C": "20000424",
    "1": "011014/0424",
    "2": "002022020424",
    "3": "00202404/0222",
    "G": "200004242212",
    "I": "0020/1014/0424",
    "D": "04001021231404",
    "E": "20000424/0212",
    "0": "0020240400",
    " ": "",
}
ART = {
    "Ridge-F_Cu.gbr": ("Copper,L1,Top", "Positive"),
    "Ridge-B_Cu.gbr": ("Copper,L2,Bot", "Positive"),
    "Ridge-F_Mask.gbr": ("Soldermask,Top", "Negative"),
    "Ridge-B_Mask.gbr": ("Soldermask,Bot", "Negative"),
    "Ridge-F_Silkscreen.gbr": ("Legend,Top", "Positive"),
    "Ridge-Edge_Cuts.gbr": ("Profile,NP", "Positive"),
}
CORNERS = [(0, 0), (WIDTH, 0), (WIDTH, HEIGHT), (0, HEIGHT), (0, 0)]


def definition():
    data = read("examples/ridge.json")
    selected = data["builds"]["d0ecc83aa7f77"]
    a = {name: (u, v, value) for name, u, v, value in data["reference"]}
    b = {name: (u, v, value) for name, u, v, value in selected}
    require(
        {n: x[:2] for n, x in a.items()} == {n: y[:2] for n, y in b.items()}, "different layout"
    )
    require(set(a) == (set(PARTS) - {"J1", "J2", "J3"}) | {"R99", "C99"}, "different population")
    pads = []
    for n, (description, x, y) in PARTS.items():
        signals = (("out" if n == "J3" else "in"), "0") if n.startswith("J") else a[n][:2]
        for i, where in enumerate((x, y)):
            pads.append(
                dict(
                    pin=f"{n}.{i + 1}",
                    grid=list(where),
                    signal=signals[i],
                    square=n.startswith("J") and i == 0,
                )
            )
    require(len({tuple(x["grid"]) for x in pads}) == len(pads), "overlapping pads")
    return dict(
        format="nullbench-fixture/1",
        board="Ridge 01",
        pitch_mm=PITCH,
        width_mm=round(WIDTH * PITCH, 2),
        height_mm=round(HEIGHT * PITCH, 2),
        reference={k: v[2] for k, v in a.items()},
        candidate={k: v[2] for k, v in b.items()},
        probe_only=["R99", "C99"],
        pads=pads,
        plated_hole_mm=1,
        pad_mm=1.95,
        mask_open_mm=2.11,
        track_mm=0.5,
        copper_layers=2,
        reference_frame="component side, x right y down from upper left",
        status="layout proposal, no fabrication or electrical qualification",
    )


def number(x):
    return f"{x:.6f}".rstrip("0").rstrip(".") or "0"


def coord(pt):
    return tuple(round(axis * PITCH, 6) for axis in pt)


def xy(pt):
    return " ".join(number(v) for v in coord(pt))


def tracks():
    return [(k, u, v) for k, pts in RUNS for u, v in zip(pts, pts[1:])]


def letters(s, cx, cy):
    dx = 0.16

    def pos(i, x, y):
        return (cx + dx * (4 * i - 2 * len(s) + 1 + int(x)), cy + dx * (int(y) - 2))

    for i, c in enumerate(s):
        for seq in GLYPHS[c].split("/"):
            points = [pos(i, x, y) for x, y in zip(seq[::2], seq[1::2])]
            yield from zip(points, points[1:])


def strokes():
    for key, center in LABELS.items():
        yield from letters(key, *center)
    for x in (2, 4, 22):
        yield from letters("G", x, 6.3)
    yield from letters("RIDGE 01", 7, 11)
    for a, b in [
        ((6.75, 3.48), (9.25, 4.52)),
        ((18.45, 4.73), (19.55, 7.27)),
        ((15.45, 9.73), (16.55, 12.27)),
    ]:
        l, t = a
        r, u = b
        c = [a, (r, t), b, (l, u), a]
        yield from zip(c, c[1:])
    # Center ticks at each signal pad, separated from the mask opening.
    for x in (2, 4, 22):
        yield (x - 0.65, 3.86), (x - 0.65, 4.14)


def gerber(name, job):
    kind, polarity = ART[name]
    copper = "Copper" in kind
    legend = "Legend" in kind
    outline = kind.startswith("Profile")
    width = job["pad_mm"] if copper else job["mask_open_mm"]
    lines = [
        "G04 Nullbench Ridge 01*",
        f"%TF.FileFunction,{kind}*%",
        f"%TF.FilePolarity,{polarity}*%",
        "%FSLAX36Y36*%",
        "%MOMM*%",
        "%LPD*%",
        "G01*",
    ]

    def at(pt, op):
        x, y = coord((pt[0], HEIGHT - pt[1]))
        return f"X{round(x * 1e6):09d}Y{round(y * 1e6):09d}D{op:02d}*"

    if not (legend or outline):
        lines.extend([f"%ADD10C,{width:.3f}*%", f"%ADD11R,{width:.3f}X{width:.3f}*%"])
        if kind == "Copper,L2,Bot":
            lines.extend(["%ADD12C,0.500*%", "D12*"])
            for _, u, v in tracks():
                lines.extend([at(u, 2), at(v, 1)])
        for square in (False, True):
            lines.append("D11*" if square else "D10*")
            lines.extend(at(pad["grid"], 3) for pad in job["pads"] if square == pad["square"])
    else:
        lines.extend(["%ADD10C,0.160*%" if legend else "%ADD10C,0.100*%", "D10*"])
        for u, v in strokes() if legend else zip(CORNERS, CORNERS[1:]):
            lines.extend([at(u, 2), at(v, 1)])
    return "\n".join(lines + ["M02*", ""])


def drill(job):
    lines = [
        "M48",
        "; #@! TF.FileFunction,Plated,1,2,PTH",
        "METRIC,TZ",
        "T01C1.000",
        "%",
        "G90",
        "G05",
        "T01",
    ]
    for p in job["pads"]:
        x, y = coord(p["grid"])
        lines.append(f"X{x:.3f}Y{job['height_mm'] - y:.3f}")
    return "\n".join(lines + ["T0", "M30", ""])


def kicad(job):
    # KiCad 6 board syntax. Each footprint is embedded and all IDs are stable.
    def uid(s):
        return str(uuid.uuid5(uuid.NAMESPACE_URL, "nullbench-ridge-01/" + s))

    layers = [
        (0, "F.Cu", "signal"),
        (31, "B.Cu", "signal"),
        (32, "B.Adhes", "user"),
        (33, "F.Adhes", "user"),
        (34, "B.Paste", "user"),
        (35, "F.Paste", "user"),
        (36, "B.SilkS", "user"),
        (37, "F.SilkS", "user"),
        (38, "B.Mask", "user"),
        (39, "F.Mask", "user"),
        (40, "Dwgs.User", "user"),
        (41, "Cmts.User", "user"),
        (42, "Eco1.User", "user"),
        (43, "Eco2.User", "user"),
        (44, "Edge.Cuts", "user"),
        (45, "Margin", "user"),
        (46, "B.CrtYd", "user"),
        (47, "F.CrtYd", "user"),
        (48, "B.Fab", "user"),
        (49, "F.Fab", "user"),
    ]
    lines = [
        "(kicad_pcb (version 20211014) (generator nullbench)",
        "  (general (thickness 1.6))",
        '  (paper "A4")',
        "  (layers",
    ]
    lines.extend(f'    ({num} "{layer}" {ty})' for num, layer, ty in layers)
    lines.extend(["  )", "  (setup (pad_to_mask_clearance 0.08))", '  (net 0 "")'])

    def net(signal):
        return f'(net {NETS[signal]} "{NET_NAMES[signal]}")'

    lines.extend("  " + net(key) for key in NETS)
    for part, (label, orig, _) in PARTS.items():
        lines.append(
            f'  (footprint "Nullbench:{part}" (layer "F.Cu") (tstamp {uid(part)}) (at {xy(orig)})'
        )
        lines.append("    (attr through_hole)")
        for i, (kind, text) in enumerate([("reference", part), ("value", label)]):
            lines.append(
                f'    (fp_text {kind} "{text}" (at 0 {i * 1.5 - 3}) (layer "F.Fab") hide (effects (font (size 1 1) (thickness 0.15))) (tstamp {uid(part + kind)}))'
            )
        for pad in job["pads"]:
            ref, idx = pad["pin"].split(".")
            if ref != part:
                continue
            offset = [v - u for u, v in zip(orig, pad["grid"])]
            shape = "rect" if pad["square"] else "circle"
            lines.append(
                f'    (pad "{idx}" thru_hole {shape} (at {xy(offset)}) (size 1.95 1.95) (drill 1) (layers "*.Cu" "*.Mask") {net(pad["signal"])} (tstamp {uid(pad["pin"])}))'
            )
        lines.append("  )")
    for i, (signal, u, v) in enumerate(tracks()):
        lines.append(
            f'  (segment (start {xy(u)}) (end {xy(v)}) (width 0.5) (layer "B.Cu") (net {NETS[signal]}) (tstamp {uid("t" + str(i))}))'
        )
    for layer, width, segments in [
        ("Edge.Cuts", "0.1", zip(CORNERS, CORNERS[1:])),
        ("F.SilkS", "0.16", strokes()),
    ]:
        for i, (u, v) in enumerate(segments):
            lines.append(
                f'  (gr_line (start {xy(u)}) (end {xy(v)}) (layer "{layer}") (width {width}) (tstamp {uid(layer + str(i))}))'
            )
    return "\n".join(lines + [")", ""])


def wiring(job):
    table = {p["pin"]: p for p in job["pads"]}
    f = io.StringIO()
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(["net", "from", "x1", "y1", "to", "x2", "y2"])
    for a, b in LINKS:
        x, y = table[a], table[b]
        require(x["signal"] == y["signal"], "wiring fault")
        writer.writerow([x["signal"], a, *x["grid"], b, *y["grid"]])
    return f.getvalue()


def files():
    job = definition()
    rows = {
        "board.json": json.dumps(job, indent=2, sort_keys=True) + "\n",
        "Ridge.kicad_pcb": kicad(job),
        "point-to-point.csv": wiring(job),
    }
    fab = {k: gerber(k, job) for k in ART}
    fab["Ridge-PTH.drl"] = drill(job)
    for k, v in fab.items():
        rows["fab/" + k] = v
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as z:
        for k, v in sorted(fab.items()):
            put(z, k, v)
    rows = {k: v.encode() for k, v in rows.items()}
    rows["Ridge-fabrication.zip"] = bundle.getvalue()
    return rows


def build(dest=ROOT, check=False):
    outputs = files()
    for name, content in outputs.items():
        p = dest / name
        if not check:
            put_once(p, content)
        require(p.read_bytes() == content, f"changed fixture export {name}")
    print(
        "Reproduced",
        len(outputs),
        "fixture files",
        hashlib.sha256(outputs["Ridge-fabrication.zip"]).hexdigest(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    build(args.out, args.check)
