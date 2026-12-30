"""Draw the receiver test and its retrospective redesign from the recorded upper bounds."""

from __future__ import annotations

import argparse
from html import escape
from pathlib import Path

from nullbench.model import read, require
from nullbench.storage import put_once

OUTPUT = Path("docs/loadline.svg")


def figure():
    material = read("output/loadline/iq-bands.json")
    tested = read("output/loadline/iq-transfer.json")["study"]
    h = tested["setting_mhz"]
    p = tested["profiles"]["2000"]["input"]
    original = material["sources"]["reference"]["input"]["upper_ppm"]
    observed = material["sources"]["repeat"]["input"]
    rows = observed["upper_ppm"]
    count = len(observed["schedule"]["bands"])
    require(h == 1512 and len(rows) == len(original) == 601, "different receiver study")
    teal, ink, soft, fail, rule = "#006d60", "#132624", "#4c605c", "#a43021", "#d8dfdd"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="530" viewBox="0 0 1120 530" role="img" aria-labelledby="title desc">',
        '<title id="title">An extra receiver test at 1,512 MHz</title>',
        '<desc id="desc">Two measured edge checks pass. The added frequency reveals excess image signal on a separate network analyzer. A switched calibration fitted to the measured grid restores the margin.</desc>',
        '<rect width="1120" height="530" rx="11" fill="#f4f6f3"/>',
    ]

    def label(x, y, s, size=16, color=ink, anchor="start", bold=False):
        out.append(
            f'<text x="{x}" y="{y}" font-family="Helvetica Neue,Arial,sans-serif" font-weight="{600 if bold else 400}" font-size="{size}" fill="{color}" text-anchor="{anchor}">{escape(s)}</text>'
        )

    def line(a, b, c, d, color=rule, w=1, dash=""):
        dots = f' stroke-dasharray="{dash}"' if dash else ""
        out.append(f'<path d="M{a} {b} L{c} {d}" stroke="{color}" stroke-width="{w}"{dots}/>')

    def dot(x, y, color):
        out.append(
            f'<circle cx="{x}" cy="{y:.2f}" fill="{color}" stroke="white" stroke-width="2.5" r="6.8"/>'
        )

    def x(k):
        return round(77 + 1.08333333333 * k, 2)

    def y(amount):
        return 407 - amount * 0.00675

    def curve(data, i, color, w):
        points = " ".join(f"{x(j)} {y(v[i]):.2f}" for j, v in enumerate(data))
        out.append(
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linejoin="round"/>'
        )

    label(39, 48, "Unwanted image amplitude", 25, bold=True)
    label(39, 78, "Two measurement archives, each with its own fixed correction", 17, soft)
    for i in range(5):
        pos = y(i * 10000)
        line(
            77,
            pos,
            727,
            pos,
            fail if i == 1 else rule,
            1.4 if i == 1 else 1,
            "6 5" if i == 1 else "",
        )
        label(63, pos + 5, str(i) + "%", 15, fail if i == 1 else soft, "end")
    for i in range(7):
        label(x(i * 100), 434, f"{1200 + i * 100:,}", 15, soft, "middle")
    for i, name, anchor in [
        (0, "Old test", "start"),
        (312, "New test", "middle"),
        (600, "Old test", "end"),
    ]:
        line(x(i), 121, x(i), 407, soft, 1, "3 5")
        label(x(i), 112, name, 15, ink, anchor, True)
    curve(original, 0, "#8b9997", 2)
    curve(rows, 0, teal, 1.7)
    for k in (0, 312, 600):
        dot(x(k), y(rows[k][0]), fail if k == 312 else ink)
    line(39, 480, 67, 480, teal, 3)
    label(76, 485, "NanoVNA", 16)
    line(188, 480, 216, 480, "#8b9997", 3)
    label(225, 485, "Manufacturer", 16)
    line(366, 480, 395, 480, fail, 1.7, "6 4")
    label(405, 485, "1% limit", 16)
    label(727, 485, "Frequency (MHz)", 16, soft, "end")
    line(772, 35, 772, 496)
    label(810, 54, "Independent replay", 20, bold=True)
    label(810, 86, "One added frequency", 16, soft)
    label(810, 133, "1,512 MHz", 37, ink, bold=True)
    for i, (freq, bound, prefix) in enumerate(
        (
            (1200, p["end_upper_ppm"][0], "≤"),
            (1800, p["end_upper_ppm"][1], "≤"),
            (h, p["probe_lower_ppm"], "≥"),
        )
    ):
        Y = 179 + i * 43
        label(810, Y, f"{freq:,} MHz", 17)
        label(1076, Y, prefix + f" {bound / 10000:.4f}%", 19, fail if i == 2 else teal, "end", True)
        line(810, Y + 13, 1076, Y + 13)
    label(810, 318, "After recalibration", 18, bold=True)
    label(810, 345, f"{count} settings fitted to 601 points", 16, soft)

    def small(v):
        return round(810 + 266 * v / 600, 2)

    for item in observed["schedule"]["bands"][1:]:
        X = small(item["first_mhz"] - 1200)
        line(X, 371, X, 465, "#bcc8c5", 1, "3 4")
    line(810, 378, 1076, 378, fail, 1.3, "5 4")
    label(810, 369, "1%", 13, fail)
    line(810, 465, 1076, 465)
    path = " ".join(f"{small(i)} {465 - 0.0087 * r[2]:.2f}" for i, r in enumerate(rows))
    out.append(
        f'<polyline points="{path}" stroke="{teal}" fill="none" stroke-width="1.35" stroke-linejoin="round"/>'
    )
    label(810, 489, "1,200", 14, soft)
    label(1076, 489, "1,800 MHz", 14, soft, "end")
    out.append("</svg>")
    return ("\n".join(out) + "\n").encode()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write", type=Path)
    args = p.parse_args()
    body = figure()
    if args.write:
        put_once(args.write, body)
    else:
        require(OUTPUT.read_bytes() == body, "different receiver figure")
    print(len(body), "bytes checked")
