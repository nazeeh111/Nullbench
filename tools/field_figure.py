"""Render the rejection margin around a real sample-count boundary as a repository figure."""

from __future__ import annotations

import argparse
from html import escape
from pathlib import Path

from nullbench.model import read, require
from nullbench.storage import put_once
from tools.field_source import ROOT, sha


def figure():
    bounds = read(ROOT / "cell/budget.json")["curves"]["B0006"]["127"]
    result = read(ROOT / "cell/example.json")
    plan = result["plan"]
    n = plan["minimum"]
    limit = plan["required_mah"] * 1000
    require(
        bounds[n - 1] == plan["one_fewer_uah"] >= limit > bounds[n] == plan["upper_uah"],
        "wrong breakpoint",
    )
    dark = "#112e2d"
    mint = "#77e3c1"
    gray = "#b1ceca"
    gold = "#ffca80"
    bg = "#f0f5f2"
    subdued = "#496460"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="390" viewBox="0 0 1120 390" role="img" aria-labelledby="title desc">',
        '<title id="title">The twenty-seventh current reading</title>',
        '<desc id="desc">On NASA cell B0006, discharge 127, the best optimistic charge bound passes below 1.4 amp hours with 27 added readings. Applying the same sample list to the next two discharges preserves that shortfall. The bounds depend on the stated load envelope.</desc>',
        '<rect x="1" y="1" width="1118" height="388" rx="20" fill="' + bg + '" stroke="#c9d9d2"/>',
        '<path d="M20 0H664V390H20Q0 390 0 370V20Q0 0 20 0" fill="' + dark + '"/>',
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]

    def txt(x, y, s, size, color=dark, bold=False, anchor="start"):
        out.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{600 if bold else 400}">{escape(s)}</text>'
        )

    def line(x, y, u, v, c, th=1, dashed=False):
        pattern = ' stroke-dasharray="6 5"' if dashed else ""
        out.append(
            f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{c}" stroke-width="{th}"{pattern}/>'
        )

    txt(32, 44, "Which reading changes the verdict?", 28, "#f6fffa", True)
    txt(32, 75, "Best upper bound minus the 1.4 Ah limit, in µAh", 18, gray)
    x = lambda k: round(114 + (k - (n - 4)) * 62)
    y = lambda v: round(208 - v * 0.115, 2)
    for level in (600, 300, 0, -300, -600):
        line(
            94,
            y(level),
            624,
            y(level),
            gold if not level else "#335754",
            1.6 if not level else 1,
            level == 0,
        )
        txt(
            80,
            y(level) + 6,
            ("+" if level > 0 else "") + str(level),
            16,
            gold if not level else gray,
            False,
            "end",
        )
    for k in range(n - 4, n + 4):
        line(x(k), y(bounds[k] - limit), x(k + 1), y(bounds[k + 1] - limit), mint, 3)
    for k in range(n - 4, n + 5):
        color = gold if k in (n - 1, n) else mint
        size = 7 if k in (n - 1, n) else 4.5
        height = y(bounds[k] - limit)
        out.append(
            f'<circle cx="{x(k)}" cy="{height}" r="{size}" fill="{color}" stroke="{dark}" stroke-width="2"/>'
        )
        txt(x(k), 332, str(k), 17, gold if k in (n - 1, n) else gray, k in (n - 1, n), "middle")
    txt(x(n - 1) - 3, 162, "+160", 18, gold, True, "middle")
    txt(x(n) - 4, 248, "−27", 18, gold, True, "middle")
    txt(356, 368, "Extra current readings", 19, gray, False, "middle")
    txt(696, 43, "NASA Ames   /   B0006", 17, subdued, True)
    txt(696, 90, "27 of 251 readings", 34, dark, True)
    txt(696, 121, "One fixed list across three discharges", 18, subdued)
    txt(696, 172, "Discharge", 17, subdued)
    txt(1084, 172, "Upper bound", 17, subdued, False, "end")
    for j, item in enumerate(result["observations"]):
        yy = 213 + 43 * j
        line(696, yy - 28, 1084, yy - 28, "#cad9d3")
        txt(
            696,
            yy,
            str(item["sequence"]) + ("   ·   design" if j == 0 else "   ·   repeat"),
            18,
            dark,
        )
        txt(1084, yy, f"{item['optimistic_uah'] / 1000000:.6f} Ah", 20, "#006756", True, "end")
    txt(696, 342, "Computed bounds under a 105% current", 16, subdued)
    txt(696, 365, "ceiling and the specified error allowances.", 16, subdued)
    out.append("</g></svg>")
    return ("\n".join(out) + "\n").encode()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    p.add_argument("--out", type=Path, default=Path("docs/fieldcheck.svg"))
    o = p.parse_args()
    raw = figure()
    if not o.check:
        put_once(o.out, raw)
    require(
        o.out.is_file() and not o.out.is_symlink() and o.out.read_bytes() == raw, "figure differs"
    )
    print("Fieldcheck figure", sha(raw))


if __name__ == "__main__":
    main()
