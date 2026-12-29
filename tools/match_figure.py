"""Draw the Match probe comparison from a complete circuit and solver checks."""

import argparse
from pathlib import Path

from nullbench.model import load_case, read, require, voltage
from nullbench.storage import put_once

ROOT = Path("output/sequence")
DEST = Path("docs/match.svg")


def generate():
    d = read(ROOT / "interior/case.json")
    spec, ref, builds = load_case(d)
    net = builds["interior"]
    v = read(ROOT / "validation/match.json")["detail"]
    ink = "#EFF7F5"
    aqua = "#62D9C9"
    quiet = "#B1C2C9"
    rose = "#FF8597"
    grid = "#31424A"
    paper = "#121E25"
    path = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="476" viewBox="0 0 1200 476" role="img" aria-labelledby="title desc">',
        '<title id="title">Four probes miss the peak. Six probes expose it.</title>',
        '<desc id="desc">Simulation of the same matching network in both panels. All four extra checks pass. A different sequence detects a gain of 0.68490 at 13,263 Hz, above the 0.600 upper limit.</desc>',
        '<rect width="1200" height="476" rx="13" fill="' + paper + '"/>',
        '<g font-family="Arial, Helvetica, sans-serif" fill="' + ink + '">',
    ]

    def text(x, y, msg, size=18, color=quiet, bold=False, align="start"):
        path.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" text-anchor="{align}" font-weight="{600 if bold else 400}">{msg}</text>'
        )

    def line(x, y, x2, y2, color=grid, w=1, dashed=False):
        tag = ' stroke-dasharray="5 6"' if dashed else ""
        path.append(
            f'<path d="M{x:.2f} {y:.2f}L{x2:.2f} {y2:.2f}" stroke="{color}" stroke-width="{w}" fill="none"{tag}/>'
        )

    def dot(x, y, r, fill, outline=paper, weight=2):
        path.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{fill}" stroke="{outline}" stroke-width="{weight}"/>'
        )

    text(38, 45, "Matching network", 26, ink, True)
    text(1162, 44, "Same unit   /   Simulated voltage gain", 19, quiet, False, "end")
    line(39, 69, 1161, 69)
    line(600, 93, 600, 434)

    def y(a):
        return 380 - (a - 0.32) * 560

    for j, label in enumerate(["seed_only", "certified"]):
        left = 102 + 580 * j
        end = left + 472
        x = lambda h: left + (h - 11100) / 3800 * (end - left)
        rows = v[label]
        text(left - 62, 113, "Four added probes" if j == 0 else "Six added probes", 22, ink, True)
        text(end, 113, "All pass" if j == 0 else "One fails", 20, rose if j else aqua, True, "end")
        y0 = y(0.6)
        path.append(
            f'<rect x="{left}" y="{y0:.2f}" width="{end - left}" height="{y(0.34) - y0:.2f}" fill="#183638"/>'
        )
        for a in (0.4, 0.5, 0.6, 0.7):
            line(
                left, y(a), end, y(a), quiet if a == 0.6 else grid, 1.5 if a == 0.6 else 1, a == 0.6
            )
            text(left - 16, round(y(a)) + 6, f"{a:.1f}", 17, quiet, False, "end")
        for f in (11500, 12500, 13500, 14500):
            line(x(f), 380, x(f), 386, quiet)
            text(round(x(f)), 411, f"{f / 1000:.1f}", 17, quiet, False, "middle")
        line(left, 380, end, 380)
        text(end, 447, "Frequency in kHz", 17, quiet, False, "end")
        text(left - 62, 447, "Gain in V/V", 17, quiet)
        text(left + 6, y0 - 11, "Limit 0.600", 17, ink)
        for device, color, w, dash in [
            (ref, quiet, 1.8, ' stroke-dasharray="5 7"'),
            (net, aqua, 3.5, ""),
        ]:
            xy = [(x(f), y(abs(voltage(device, f)))) for f in range(11100, 14901, 5)]
            points = " ".join(f"{a:.1f},{b:.1f}" for a, b in xy)
            path.append(
                f'<polyline points="{points}" stroke="{color}" fill="none" stroke-width="{w}"{dash}/>'
            )
        for row in rows:
            h = row["hz"]
            g = row["gain"]
            require(
                abs(abs(voltage(net, h)) - g) < 1e-9 and spec.band(h).maximum == 0.6,
                "solver disagreement",
            )
            fail = row["nominal"] == "fail"
            dot(x(h), y(g), 7, rose if fail else ink)
            if fail:
                dot(x(h), y(g), 13, "none", rose, 2)
                line(x(h), y(g) - 14, x(h), 151, rose)
                text(round(x(h)), 143, "13,263 Hz   ·   0.68490", 18, rose, True, "middle")
        text(end - 8, y(0.355), "Control", 16, quiet, False, "end")
    path.append("</g></svg>")
    return "\n".join(path) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=DEST)
    a = p.parse_args()
    put_once(a.out, generate().encode())
