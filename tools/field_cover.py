"""Generate the public converter illustration from the held sweep error summaries."""

from __future__ import annotations

import argparse
from html import escape
from pathlib import Path

from nullbench.model import read, require
from nullbench.storage import put_once
from tools.field_source import ROOT, sha


def figure():
    r = read(ROOT / "adc/link.json")
    old = r["endpoint_error_centi"]
    new = r["fixed_error_q8"]
    packet = r["review"]
    report = packet["comparison"]
    check = packet["repair"]
    require(
        report["endpoint_pass"]
        and packet["observed"]
        and check["passed"]
        and packet["regression"]["settings"] == [0, 120, 238, 255],
        "unverified figure",
    )
    base = "#102c2d"
    tint = "#d3e2db"
    teal = "#77e3bd"
    amber = "#ffc675"
    grid = "#325253"
    ink = "#163430"
    second = "#506761"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="410" viewBox="0 0 1120 410" role="img" aria-labelledby="heading desc">',
        '<title id="heading">Error on a second analog loopback sweep</title>',
        '<desc id="desc">Both endpoints pass. Two internal checks expose the endpoint fit. A piecewise integer correction stays inside the target on all 256 commands.</desc>',
        '<rect width="1120" height="410" rx="16" fill="#f1f6f3"/>',
        f'<path d="M16 0H746V410H16Q0 410 0 394V16Q0 0 16 0" fill="{base}"/>',
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]

    def label(x, y, value, size, color, anchor="start", bold=False):
        out.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{600 if bold else 400}">{escape(value)}</text>'
        )

    def line(x, y, u, v, c, t=1, d=""):
        dash = f' stroke-dasharray="{d}"' if d else ""
        out.append(
            f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{c}" stroke-width="{t}"{dash}/>'
        )

    def circle(x, y, c, r=5):
        out.append(
            f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}" stroke="{base}" stroke-width="2"/>'
        )

    def x(k):
        return round(68 + 635 * k / 255, 2)

    def y(a):
        return round(133 - 10.2 * a, 2)

    label(30, 44, "Where the link lost accuracy", 27, "#ffffff", bold=True)
    for at, c, s in [(32, amber, "Endpoint trim"), (234, teal, "Integer repair")]:
        line(at, 74, at + 23, 74, c, 3)
        label(at + 32, 80, s, 18, c)
    label(708, 80, "Error in command units", 17, tint, "end")
    out.append(f'<rect x="68" y="{y(2)}" width="635" height="40.8" fill="#1d4944"/>')
    for z in (0, -5, -10, -15, -20):
        line(68, y(z), 703, y(z), grid)
        label(54, y(z) + 6, str(z).replace("-", "−"), 17, tint, "end")
    for z in (-2, 2):
        line(68, y(z), 703, y(z), teal, 1, "6 5")
    for z in (0, 64, 128, 192, 255):
        label(x(z), 365, str(z), 17, tint, "middle")
    for seq, q, c in [(new, 256, teal), (old, 100, amber)]:
        pts = " ".join(f"{x(j)},{y(e / q)}" for j, e in enumerate(seq))
        out.append(
            f'<polyline points="{pts}" stroke="{c}" fill="none" stroke-width="2.8" stroke-linejoin="round"/>'
        )
    for a in (0, 120, 238, 255):
        h = y(old[a] / 100)
        circle(x(a), h, teal if a in (0, 255) else amber, 6)
        if a not in (0, 255):
            line(x(a), h + 8, x(a), h + 28, amber, 1.5)
            label(
                x(a) + (1 if a == 238 else 0),
                h + 48,
                str(a),
                19,
                amber,
                "start" if a == 238 else "middle",
                True,
            )
    label(387, 394, "Command sent to the analog output", 18, tint, "middle")
    label(774, 44, "Repeat sweep  /  ESP32", 18, second)
    label(774, 95, f"{report['direct_misses']} misses", 34, ink, bold=True)
    label(774, 126, "Both endpoints still passed.", 19, second)
    line(775, 151, 1088, 151, "#c5d6cf")
    label(774, 185, "Add two tests", 19, second)
    label(774, 222, "120 and 238", 29, ink, bold=True)
    label(774, 251, "Any one result can be discarded.", 17, second)
    line(775, 275, 1088, 275, "#c5d6cf")
    label(774, 314, "After integer correction", 19, second)
    label(
        774, 352, f"{len(new) - len(check['misses'])} / {len(new)} pass", 29, "#006857", bold=True
    )
    label(774, 381, "Within ±2 commands at ±4 counts", 17, second)
    out.append("</g></svg>")
    return ("\n".join(out) + "\n").encode()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("docs/field-link.svg"))
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    raw = figure()
    if not args.check:
        put_once(args.out, raw)
    require(not args.out.is_symlink() and args.out.read_bytes() == raw, "changed plate")
    print(sha(raw))


if __name__ == "__main__":
    main()
