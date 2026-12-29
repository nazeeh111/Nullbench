"""Independently check saved CAD, PTH drill, wiring, Gerber geometry and electrical nets.

The default path uses a small parser for this board's emitted RS-274X subset.
The optional path uses separate KiUtils and pcb-tools parsers on the same files.
Neither path replaces the board editor's design rule checker or a vendor review.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
import re
import zipfile
from itertools import combinations
from pathlib import Path

from nullbench.model import canonical, read, require
from nullbench.netlist import parse
from nullbench.storage import put_once

DIM = (60.96, 38.1)
PARTS = ("J1", "J2", "J3", "R1", "R2", "R3", "L1", "C1")
PINS = {f"{k}.{i}" for k in PARTS for i in (1, 2)}
LAYERS = ("F_Cu", "B_Cu", "F_Mask", "B_Mask", "F_Silkscreen", "Edge_Cuts", "PTH")
NAMES = dict(zip(LAYERS, ["Ridge-" + n + (".drl" if n == "PTH" else ".gbr") for n in LAYERS]))


def point(x, y):
    return (round(x, 6), round(y, 6))


def flip(x, y):
    return point(x, DIM[1] - y)


def inspect_gerber(text):
    require(
        "%FSLAX36Y36*%" in text and "%MOMM*%" in text and text.strip().endswith("M02*"),
        "wrong Gerber units or end",
    )
    apertures = {}
    selected = None
    start = None
    result = []
    for l in text.splitlines():
        if l.startswith("%ADD"):
            n, shape, width, other = re.fullmatch(
                r"%ADD(\d+)(C|R),([\d.]+)(?:X([\d.]+))?\*%", l
            ).groups()
            require(
                n not in apertures
                and ((shape == "C" and other is None) or (shape == "R" and width == other)),
                "bad aperture",
            )
            apertures[n] = (shape, float(width))
        elif l.startswith("D"):
            selected = apertures[l[1:-1]]
        elif l.startswith("X"):
            x, y, command = re.fullmatch(r"X(\d{9})Y(\d{9})D(01|02|03)\*", l).groups()
            require(selected is not None, "aperture missing")
            here = flip(int(x) * 1e-6, int(y) * 1e-6)
            if command == "03":
                result.append((selected[0], here, here, selected[1]))
            elif command == "01":
                require(start is not None and selected[0] == "C" and start != here, "bad stroke")
                result.append(("L", start, here, selected[1]))
            start = here
        else:
            require(
                l
                in ("G04 Nullbench Ridge 01*", "%FSLAX36Y36*%", "%MOMM*%", "%LPD*%", "G01*", "M02*")
                or l.startswith("%TF."),
                "unexpected export command",
            )
    return result


def inspect_drill(text):
    require(
        "METRIC,TZ" in text and "T01C1.000" in text and text.endswith("M30\n"), "bad drill header"
    )
    rows = []
    for line in text.splitlines():
        if line.startswith("X"):
            x, y = re.fullmatch(r"X(\d+\.\d+)Y(\d+\.\d+)", line).groups()
            p = flip(float(x), float(y))
            rows.append(("D", p, p, 1.0))
        else:
            require(
                line
                in (
                    "M48",
                    "; #@! TF.FileFunction,Plated,1,2,PTH",
                    "METRIC,TZ",
                    "T01C1.000",
                    "%",
                    "G90",
                    "G05",
                    "T01",
                    "T0",
                    "M30",
                ),
                "unexpected drill command",
            )
    return rows


def bounds(item):
    _, a, b, width = item
    r = width / 2
    return (min(a[0], b[0]) - r, min(a[1], b[1]) - r, max(a[0], b[0]) + r, max(a[1], b[1]) + r)


def gap(a, b):
    ax, ay, ar, ab = bounds(a)
    bx, by, br, bb = bounds(b)
    return math.hypot(max(0, ax - br, bx - ar), max(0, ay - bb, by - ab))


def contracts(job):
    # Re-derive endpoints from the two separately saved SPICE files.
    result = None
    for mode, name in [("reference", "nominal"), ("candidate", "shifted")]:
        rows = parse(Path(f"examples/spice/{name}.cir").read_text())
        require({k: v for k, _, _, v in rows} == job[mode], "SPICE values differ")
        nets = {"J1.1": "in", "J2.1": "in", "J3.1": "out", "J1.2": "0", "J2.2": "0", "J3.2": "0"}
        for k, a, b, _ in rows:
            if k in ("C99", "R99"):
                require((a, b) == ("out", "0"), "probe model differs")
                continue
            nets[k + ".1"] = a
            nets[k + ".2"] = b
        require(set(nets) == PINS and (result is None or nets == result), "SPICE terminal mismatch")
        result = nets
    return result


def independent_read(root, layers, pins):
    import gerber
    from kiutils.board import Board

    cad = Board().from_file(str(root / "Ridge.kicad_pcb"))
    count = 0
    for k, name in NAMES.items():
        path = root / "fab" / name
        parsed = gerber.loads(path.read_text(), filename=str(path))
        require(parsed.units == "metric", "external unit mismatch")
        observed = []
        for q in parsed.primitives:
            kind = type(q).__name__
            if kind == "Line":
                observed.append(("L", flip(*q.start), flip(*q.end), q.aperture.diameter))
            elif kind in ("Drill", "Circle", "Rectangle"):
                at = flip(*q.position)
                if kind == "Rectangle":
                    require(q.width == q.height, "unexpected pad ratio")
                observed.append(
                    (
                        {"Drill": "D", "Circle": "C", "Rectangle": "R"}[kind],
                        at,
                        at,
                        q.width if kind == "Rectangle" else q.diameter,
                    )
                )
            else:
                raise ValueError("unexpected aperture")
        require(
            sorted(observed) == sorted(layers[k]), f"external CAM interpretation differs {name}"
        )
        count += len(observed)

    def xy(p):
        return point(p.X, p.Y)

    cadnets = {n.number: n.name for n in cad.nets}

    def normalized(signal):
        return "0" if signal == "GND" else signal.lower()

    identities = {}
    for package in cad.footprints:
        require(package.layer == "F.Cu" and not package.position.angle, "unsupported rotation")
        for p in package.pads:
            require(
                p.type == "thru_hole"
                and p.drill.diameter == 1
                and p.size.X == p.size.Y == 1.95
                and p.layers == ["*.Cu", "*.Mask"]
                and p.net.name == cadnets[p.net.number],
                "CAD pad differs",
            )
            pt = point(package.position.X + p.position.X, package.position.Y + p.position.Y)
            identities[package.entryName + "." + p.number] = (
                pt,
                normalized(p.net.name),
                p.shape == "rect",
            )
    require(identities == pins and len(cad.footprints) == 8, "CAD population or nets differ")
    segments = []
    for t in cad.traceItems:
        require(t.layer == "B.Cu" and t.width == 0.5, "unexpected track")
        segments.append(("L", xy(t.start), xy(t.end), t.width))
    require(
        sorted(segments) == sorted(p for p in layers["B_Cu"] if p[0] == "L"),
        "CAD routing and Gerber differ",
    )
    for layer, k in [("Edge.Cuts", "Edge_Cuts"), ("F.SilkS", "F_Silkscreen")]:
        actual = [
            ("L", xy(g.start), xy(g.end), g.width) for g in cad.graphicItems if g.layer == layer
        ]
        require(sorted(actual) == sorted(layers[k]), "CAD graphic and Gerber differ")
    return {
        "external_files": 8,
        "parsed_primitives": count,
        "cad_footprints": len(cad.footprints),
        "cad_segments": len(segments),
    }


def audit(root, external=False):
    job = read(root / "board.json")
    require((job["width_mm"], job["height_mm"]) == DIM and job["pitch_mm"] == 2.54, "board size")
    require(set(job["probe_only"]) == {"R99", "C99"}, "probe loading")
    pins = {
        p["pin"]: (point(*(v * 2.54 for v in p["grid"])), p["signal"], p["square"])
        for p in job["pads"]
    }
    require(
        len(pins) == len(job["pads"]) == len({p[0] for p in pins.values()}) == 16,
        "missing or repeated pad",
    )
    require({k: v[1] for k, v in pins.items()} == contracts(job), "SPICE connections differ")
    contacts = {pt: signal for pt, signal, _ in pins.values()}
    layers = {}
    with zipfile.ZipFile(root / "Ridge-fabrication.zip") as z:
        require(
            sorted(z.namelist()) == sorted(NAMES.values()) and z.testzip() is None,
            "unexpected fabrication archive",
        )
        for k, name in NAMES.items():
            p = (root / "fab" / name).read_bytes()
            require(z.read(name) == p, "fabrication bundle drift")
            layers[k] = (inspect_drill if k == "PTH" else inspect_gerber)(p.decode("ascii"))
    require(
        len(layers["PTH"]) == 16 and {x[1] for x in layers["PTH"]} == set(contacts),
        "misaligned drill",
    )
    ring = (1.95 - 1) / 2
    for k, size in [("F_Cu", 1.95), ("B_Cu", 1.95), ("F_Mask", 2.11), ("B_Mask", 2.11)]:
        expected = sorted(("R" if sq else "C", pt, pt, size) for pt, signal, sq in pins.values())
        require(sorted(p for p in layers[k] if p[0] != "L") == expected, "different flashes")
        if k != "B_Cu":
            require(len(layers[k]) == 16, "unexpected top routing or mask lines")
    a, b = DIM
    corners = [(0, 0), (a, 0), (a, b), (0, b), (0, 0)]
    require(
        layers["Edge_Cuts"] == [("L", s, t, 0.1) for s, t in zip(corners, corners[1:])],
        "board outline differs",
    )

    def find_networks(links):
        sets = {p: {p} for p in contacts}
        for s, t in links:
            united = sets.get(s, {s}) | sets.get(t, {t})
            for p in united:
                sets[p] = united
        families = {}
        for p, members in sets.items():
            labels = {contacts[q] for q in members if q in contacts}
            require(len(labels) == 1, "short or floating trace")
            label = labels.pop()
            if label in families:
                require(families[label] == members, "broken trace")
            families[label] = members
        require(len(families) == 5, "wrong network count")
        return {p: k for k, members in families.items() for p in members}

    tracks = [(u, v) for kind, u, v, d in layers["B_Cu"] if kind == "L"]
    require(
        all(
            (u[0] == v[0] or u[1] == v[1]) and d == 0.5 for k, u, v, d in layers["B_Cu"] if k == "L"
        ),
        "unsupported geometry",
    )
    connected = find_networks(tracks)
    with (root / "point-to-point.csv").open() as f:
        pairs = list(csv.DictReader(f))
    joins = []
    for row in pairs:
        p, net, _ = pins[row["from"]]
        q, other, _ = pins[row["to"]]
        require(
            net == other == row["net"]
            and p == point(float(row["x1"]) * 2.54, float(row["y1"]) * 2.54)
            and q == point(float(row["x2"]) * 2.54, float(row["y2"]) * 2.54),
            "jumper terminals differ",
        )
        joins.append((p, q))
    require(find_networks(joins) == contacts and len(joins) == 11, "alternate wiring differs")
    # Axis-aligned bounding boxes enclose pads, caps and strokes. Distances
    # between them are conservative lower bounds on copper clearances.
    edges = []
    for p in layers["B_Cu"] + layers["F_Silkscreen"] + layers["F_Mask"]:
        x, y, r, d = bounds(p)
        edges.extend([x, y, a - r, b - d])
    clearance = min(
        gap(x, y) for x, y in combinations(layers["B_Cu"], 2) if connected[x[1]] != connected[y[1]]
    )
    silk = min(gap(x, y) for x in layers["F_Silkscreen"] for y in layers["F_Mask"])
    web = min(gap(x, y) for x, y in combinations(layers["F_Mask"], 2))
    require(
        min(edges) > 0.6 and clearance >= 0.4 and silk >= 0.14 and web >= 0.2,
        "spacing or edge check failed",
    )
    physical = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in ["board.json", "Ridge.kicad_pcb", "Ridge-fabrication.zip", "point-to-point.csv"]
    }
    add = independent_read(root, layers, pins) if external else {}
    return dict(
        format="nullbench-fixture-audit/1",
        terminals=len(pins),
        nets=len(set(contacts.values())),
        copper_segments=len(tracks),
        plated_holes=len(layers["PTH"]),
        jumpers=len(joins),
        minimums_mm=dict(
            annulus=round(ring, 3),
            copper_gap=round(clearance, 3),
            to_edge=round(min(edges), 3),
            legend_to_opening=round(silk, 3),
            mask_web=round(web, 3),
        ),
        inputs=physical,
        external=add,
        native_drc=False,
        manufactured=False,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("instruments/fixture"))
    p.add_argument("--external", action="store_true")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    result = audit(a.root, a.external)
    if a.out:
        put_once(a.out, (canonical(result) + "\n").encode())
    print(result)
