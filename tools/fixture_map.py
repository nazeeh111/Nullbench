"""Render the wiring instructions from the audited assembly coordinates."""

from __future__ import annotations

from html import escape
from pathlib import Path

from nullbench.model import read, require
from nullbench.storage import put_once
from tools.fixture import HEIGHT, ROOT, RUNS, WIDTH, definition


def render():
    doc = definition()
    frame = []
    add = frame.append
    ink = "#12262d"
    muted = "#415c61"
    teal = "#006a61"
    paper = "#fbfcf9"
    ground = "#54656c"
    signal = "#04776b"
    secondary = "#995337"
    grid = "#bdcbc8"

    def xy(x, y):
        return 63 + 31 * x, 135 + 31 * y

    def rect(x, y, w, h, color, r=0, stroke="none", width=1):
        add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{color}" stroke="{stroke}" stroke-width="{width}"/>'
        )

    def text(x, y, string, size=15, color=ink, weight=400, align="start", mono=False):
        f = "Menlo, Consolas, monospace" if mono else "Helvetica, Arial, sans-serif"
        add(
            f'<text x="{x}" y="{y}" text-anchor="{align}" font-family="{f}" font-size="{size}" fill="{color}" font-weight="{weight}">{escape(str(string))}</text>'
        )

    def circle(x, y, r, fill, stroke="none", width=1):
        add(
            f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'
        )

    def line(x1, y1, x2, y2, c=grid, w=1):
        add(
            f'<path d="M{x1} {y1}L{x2} {y2}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round"/>'
        )

    def mark(i, j, string, offset=0, size=14, color=ink):
        x, y = xy(i, j)
        text(x, y + offset, string, size, color, 600, "middle")

    add(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1250" height="836" viewBox="0 0 1250 836" role="img" aria-labelledby="title desc">'
    )
    add(
        '<title id="title">Nullbench Ridge 01 fixture assembly</title><desc id="desc">Component-side pad locations and net routing. Reference and candidate values are listed at right. Build each separately. Review all connections without power.</desc>'
    )
    rect(0, 0, 1250, 836, paper)
    rect(50, 44, 6, 54, teal)
    text(74, 62, "NULLBENCH     /     PASSIVE FIXTURE     /     RIDGE 01", 14, teal, 500, mono=True)
    text(73, 100, "Two builds, one wiring pattern", 33, ink, 700)
    text(1200, 65, "60.96 × 38.10 mm", 18, ink, 500, "end", True)
    text(
        1200,
        92,
        "Component view   ·   2.54 mm grid   ·   Diagram not to scale",
        15,
        muted,
        400,
        "end",
    )
    rect(*xy(0, 0), WIDTH * 31, HEIGHT * 31, "#edf3ef", 4, ink, 1.8)
    for i in range(1, WIDTH):
        for j in range(1, HEIGHT):
            if j != 1 and i != 1:
                circle(*xy(i, j), 1.5, grid)
        if i % 2 == 0:
            x, y = xy(i, 1)
            text(x, y + 3, i, 12, muted, 400, "middle", True)
    for j in range(2, HEIGHT):
        x, y = xy(1, j)
        text(x, y + 4, j, 12, muted, 400, "middle", True)
    for net, vertices in RUNS:
        for a, b in zip(vertices, vertices[1:]):
            line(
                *xy(*a),
                *xy(*b),
                ground if net == "0" else secondary if net in ("n1", "n2") else signal,
                5,
            )
    for i in (4, 19):
        circle(*xy(i, 13), 5, ground)
    for k, x, name in [("J1", 2, "Drive"), ("J2", 4, "CH1"), ("J3", 22, "CH2")]:
        mark(x, 2, k, 2)
        mark(x, 3, name, -3, 15, teal)
        u, v = xy(x, 4)
        rect(u - 19, v - 18, 38, 67, "none", 5, ink, 1.3)
        text(u + 21, v + 36, "G", 11, ground, 600)
    # Straight component spans are gray. Only colored lines are jumpers.
    for a, b in [
        ((6, 4), (10, 4)),
        ((12, 4), (12, 6)),
        ((12, 9), (14, 9)),
        ((19, 4), (19, 8)),
        ((16, 9), (16, 13)),
    ]:
        line(*xy(*a), *xy(*b), ink, 2.5)
    for x, y, vertical in [(8, 4, False), (19, 6, True), (16, 11, True)]:
        a, b = xy(x, y)
        w, h = (24, 71) if vertical else (71, 24)
        rect(a - w / 2, b - h / 2, w, h, "#fcf5e5", 4, ink, 1.5)
        if vertical:
            line(a - 9, b - 26, a + 9, b - 26, secondary, 1.4)
            line(a - 9, b + 26, a + 9, b + 26, secondary, 1.4)
        else:
            line(a - 26, b - 9, a - 26, b + 9, secondary, 1.4)
            line(a + 26, b - 9, a + 26, b + 9, secondary, 1.4)
    mark(8, 3, "R1", 0, 16)
    mark(17.65, 6, "R2", 4, 16)
    mark(17.45, 11, "R3", 5, 16)
    cx, cy = xy(12, 5)
    rect(cx - 22, cy - 20, 44, 40, "#e0f4ed", 7, teal, 1.6)
    for dy in (-11, -4, 3, 10):
        add(
            f'<path d="M{cx - 12} {cy + dy}c4 -7 20 -7 24 0" fill="none" stroke="{teal}" stroke-width="2.3"/>'
        )
    mark(13.5, 5, "L1", 4, 16)
    cx, cy = xy(13, 9)
    rect(cx - 17, cy - 25, 34, 50, "#fae4d0", 6, secondary, 1.6)
    for d in (-4, 4):
        line(cx + d, cy - 13, cx + d, cy + 13, secondary, 2.5)
    mark(13, 7.75, "C1", 0, 16)
    for pad in doc["pads"]:
        a, b = xy(*pad["grid"])
        if pad["square"]:
            rect(a - 10, b - 10, 20, 20, "#eecc89", 1, ink, 1.5)
        else:
            circle(a, b, 10, "#eecc89", ink, 1.5)
        circle(a, b, 4.5, ink)
    mark(8.4, 13.8, "COMMON RETURN", 0, 13, ground)
    mark(15.5, 3, "OUTPUT NODE", 0, 12, signal)
    rect(209, 327, 206, 167, "#edf3ef", 3)
    text(219, 352, "Square pads carry signals.", 14, ink, 600)
    text(219, 375, "The lower pad of each pair", 14, muted)
    text(219, 396, "is the common return.", 14, muted)
    text(219, 437, "Follow the colored wires.", 14, ink, 600)
    text(219, 460, "Avoid bridging the leads", 14, muted)
    text(219, 481, "of any component.", 14, muted)
    for i, (label, col) in enumerate(
        [("Signal", signal), ("Common", ground), ("Series branch", secondary)]
    ):
        x = 64 + i * 178
        line(x, 629, x + 32, 629, col, 5)
        text(x + 43, 635, label, 15, muted, 500)
    text(807, 635, "16 holes · 5 nets", 14, ink, 400, "end", True)
    text(852, 161, "Population", 23, ink, 600)
    for x, t in [(852, "Part"), (1020, "Reference"), (1198, "Candidate")]:
        text(x, 202, t, 15, muted, 500, "start" if x == 852 else "end")
    line(850, 216, 1200, 216)
    for i, (r, a, b) in enumerate(
        [
            ("R1", "33 Ω", "33 Ω"),
            ("R2", "22 kΩ", "22 kΩ"),
            ("L1", "10 mH", "10 mH"),
            ("C1", "6.8 nF", "8.2 nF"),
            ("R3*", "4.7 kΩ", "39 Ω"),
        ]
    ):
        y = 246 + 44 * i
        if a != b:
            rect(844, y - 23, 362, 42, "#e2f1eb")
        text(852, y, r, 16, ink, 600)
        text(1020, y, a, 16, ink, 400, "end", True)
        text(1198, y, b, 16, teal if a != b else ink, 600 if a != b else 400, "end", True)
        line(850, y + 20, 1200, y + 20)
    for i, t in enumerate(
        [
            "* Target total loss in the branch. Subtract",
            "the measured inductor, capacitor and lead",
            "losses before choosing the physical R3.",
        ]
    ):
        text(851, 474 + 21 * i, t, 15, muted, 400)
    for i, t in enumerate(
        [
            "The CH2 probe and cable provide R99",
            "and C99. Do not populate extra parts.",
            "Qualify their loading at the terminals.",
        ]
    ):
        text(851, 558 + 21 * i, t, 15, muted, 400)
    line(50, 663, 1200, 663)
    for i, (label, t, u) in enumerate(
        [
            (
                "01    Inspect offline",
                "Check wiring, clearances and component",
                "losses with the fixture disconnected.",
            ),
            (
                "02    Commission the bench",
                "Verify the source, external current limit",
                "and both channels before fitting a board.",
            ),
            (
                "03    Compare one at a time",
                "Measure the reference first. Disconnect",
                "before swapping in the candidate.",
            ),
        ]
    ):
        x = 55 + 390 * i
        text(x, 700, label, 17, ink, 600)
        text(x, 727, t, 15, muted)
        text(x, 748, u, 15, muted)
    rect(50, 774, 1150, 38, ink)
    text(
        65,
        799,
        "Unpowered passive circuit only    /    Inspect docs/BENCH.md before use    /    No physical build or electrical qualification",
        14,
        paper,
        500,
    )
    add("</svg>")
    return "\n".join(frame) + "\n"


def generate(out=ROOT, check=False):
    target = Path(out) / "assembly.svg"
    require(read(Path(out) / "board.json") == definition(), "different CAD population")
    result = render().encode()
    if not check:
        put_once(target, result)
    require(target.read_bytes() == result, "assembly diagram differs")


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    generate(args.out, args.check)
