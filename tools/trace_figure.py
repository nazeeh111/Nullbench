"""Plot two compatible circuits and their sealed plan directly from the solver."""

from __future__ import annotations

import argparse
from pathlib import Path

from nullbench.model import require
from nullbench.storage import put_once
from tools.trace_lab import demonstration


def render():
    import json

    v = demonstration()[1]
    summary = json.loads(v["files"]["dispatch.json"])
    proof = json.loads(v["files"]["proof.json"])
    plot = v["plot"]
    a, b = plot["examples"]
    q1, q2 = v["simulation"]["actions"]
    require(
        [a["index"], b["index"]] == summary["disjoint"]
        and proof["fixed"]["status"] == "optimal"
        and q1["grade"] == "uncertain"
        and q2["grade"] == "fail"
        and q1["minimum"] == q2["minimum"],
        "figure requires a proved two-test example",
    )
    sea = "#75e6d3"
    amber = "#ffc974"
    ink = "#f4fcf7"
    quiet = "#b8cecc"
    line_color = "#325054"
    items = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 506" width="1200" height="506" role="img" aria-labelledby="title desc">',
        '<title id="title">Two feasible explanations need different rejection frequencies</title>',
        '<desc id="desc">A healthy control and two compatible notch responses. A simulated retest is uncertain at 16,000 Hz and fails at 15,886 Hz. The minimum fixed cost for the stated model is 178.428 milliseconds.</desc>',
        '<rect width="1200" height="506" rx="15" fill="#10272b"/>',
    ]

    def text(x, y, string, size=16, col=ink, bold=400, align="start", mono=False):
        from html import escape

        family = "Menlo, Consolas, monospace" if mono else "Arial, Helvetica, sans-serif"
        items.append(
            f'<text x="{x:.2f}" y="{y:.2f}" fill="{col}" font-size="{size}" font-family="{family}" font-weight="{bold}" text-anchor="{align}">{escape(str(string))}</text>'
        )

    def rule(x1, y1, x2, y2, color=line_color, w=1, dash=None):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        items.append(
            f'<path d="M{x1:.2f} {y1:.2f} L{x2:.2f} {y2:.2f}" fill="none" stroke="{color}" stroke-width="{w}"{extra}/>'
        )

    def circle(x, y, r, c, border="#10272b"):
        items.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{c}" stroke="{border}" stroke-width="2"/>'
        )

    lo, hi = plot["zoom"]
    x = lambda h: 83 + 710 * (h - lo) / (hi - lo)
    y = lambda h: 410 - 281 * h
    text(34, 47, "Two circuits fit the same eight readings", 25, ink, 600)
    text(34, 79, "Gain  ·  V/V", 16, quiet)
    for u, label, c in [(416, "Control", quiet), (561, "Fit A", sea), (664, "Fit B", amber)]:
        rule(u, 73, u + 31, 73, c, 2.8, "6 4" if u == 416 else None)
        text(u + 41, 79, label, 16, c)
    top = y(q1["maximum"])
    bot = y(q1["minimum"])
    items.append(
        f'<rect x="83" y="{top:.2f}" width="710" height="{bot - top:.2f}" fill="#235052"/>'
    )
    for h in [15700, 15800, 15900, 16000, 16100]:
        rule(x(h), 105, x(h), 411)
        text(x(h), 439, f"{h / 1000:.1f}", 15, quiet, 400, "middle", True)
    for g in [0, 0.25, 0.5, 0.75, 1]:
        rule(83, y(g), 793, y(g))
        text(69, y(g) + 5, f"{g:.2f}", 15, quiet, 400, "end", True)
    for yy in [bot, top]:
        rule(83, yy, 793, yy, "#66948e", 1, "3 4")
    for curve, color, dash in [
        (plot["reference"], quiet, ' stroke-dasharray="7 5"'),
        (a["curve"], sea, ""),
        (b["curve"], amber, ""),
    ]:
        points = " ".join(
            f"{x(h):.2f},{y(z):.2f}"
            for h, z in zip(plot["axis"], curve, strict=True)
            if lo <= h <= hi
        )
        items.append(
            f'<polyline points="{points}" stroke="{color}" stroke-width="{2 if dash else 3}" stroke-linejoin="round" fill="none"{dash}/>'
        )
    for i, q in enumerate([q1, q2], 1):
        xx = x(q["hz"])
        rule(xx, 112, xx, 410, "#9db3b2", 1, "3 5")
        circle(xx, 103, 12, "#dff2e9")
        text(xx, 108, i, 14, "#10272b", 650, "middle", True)
        yy = y(q["gain"])
        items.append(
            f'<path d="M{xx:.2f} {yy - 8:.2f}l8 8-8 8-8-8Z" fill="#f8fcfb" stroke="#10272b" stroke-width="2"/>'
        )
    text(793, 439, "kHz", 14, quiet, 400, "end")
    text(
        34,
        481,
        f"Shading shows the {q1['minimum']:.2f} to {q1['maximum']:.2f} V/V specification. Diamonds show the simulated unit.",
        16,
        quiet,
    )
    rule(832, 32, 832, 475, "#436164")
    text(866, 47, "Simulated retest", 24, ink, 600)
    for i, q in enumerate([q1, q2], 1):
        yy = 93 + (i - 1) * 135
        color = amber if i == 1 else "#ff9e88"
        text(866, yy, f"{i:02d}", 16, quiet, 500, "start", True)
        text(907, yy, f"{q['hz']:,} Hz", 22, ink, 600, "start", True)
        text(907, yy + 37, f"{q['gain']:.4f} ± {q['guard']:.3f}", 18, quiet, 400, "start", True)
        text(907, yy + 71, "Uncertain" if i == 1 else "Below limit", 18, color, 550)
        rule(865, yy + 94, 1166, yy + 94)
    text(866, 363, "Minimum added time", 17, quiet)
    text(864, 414, f"{summary['price_us'] / 1000:.3f} ms", 35, sea, 600, "start", True)
    text(866, 449, "Two new settings", 16, ink)
    text(866, 476, "All eight original checks retained", 16, quiet)
    items.append("</svg>")
    return "\n".join(items) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write", action="store_true", help="emit a new figure only if absent")
    args = p.parse_args()
    path = Path("docs/trace.svg")
    current = render()
    if args.write:
        put_once(path, current.encode())
    require(path.read_text() == current, "different numerical figure")
    print("Verified", path)
