"""Explanations that do not require a guessed faulty netlist."""

from __future__ import annotations

import itertools

from nullbench.model import require
from tools.branch_box import add, multiply
from tools.inverse import compatible, links
from tools.next_probe import choose, context, exact_point, infer, meet


def equal_polynomials(a, b):
    return all(x == y for x, y in itertools.zip_longest(a, b, fillvalue=0))


def indistinguishable(a, b):
    """Compare the three coefficients of W after cross multiplication.

    Equal implies equal complex transfer for the same physical parameters
    at every nonsingular frequency. The reverse is not required.
    """
    return (
        a.kind == b.kind
        and equal_polynomials(multiply(a.n, b.d), multiply(b.n, a.d))
        and equal_polynomials(multiply(a.m, b.z), multiply(b.m, a.z))
        and equal_polynomials(
            add(multiply(a.n, b.z), multiply(a.m, b.d)), add(multiply(b.n, a.z), multiply(b.m, a.d))
        )
    )


def aliases(data, report):
    names = {v["site"] for v in report.get("remaining", [])}
    if len(names) < 2:
        return []
    groups = []
    for link in links(data["reference"], data["mode"]):
        if link.name not in names:
            continue
        group = next((g for g in groups if indistinguishable(g[0], link)), None)
        if group is None:
            groups.append([link])
        else:
            group.append(link)
    return [[link.name for link in g] for g in groups if len(g) > 1]


def residuals(data, report):
    """For inconsistent data, seek concrete explanations for all but one row.

    Leave the original report blocked. Failure to find an example is inconclusive.
    """
    if report["status"] != "inconsistent":
        return []
    s, ref, _, rows, limits = context(data)
    out = []
    for i, (tone, real, imag, radius, _) in enumerate(rows):
        remaining = rows[:i] + rows[i + 1 :]
        if not remaining:
            break
        possible, _, control = infer(s, ref, remaining, limits, data["mode"])
        if control:
            link = next(iter(links(ref, data["mode"])))
            point = None
        else:
            match = next((x for x in possible if x.example is not None), None)
            if not match:
                continue
            link, point = match.link, match.example
            require(compatible(point, match.tests), "unsupported leave-one-out example")
        x, y = link.at(point, tone.hz)
        dist = (x - real) ** 2 + (y - imag) ** 2
        require(dist > radius**2, "inconsistent rejection")
        out.append(
            dict(
                index=i,
                **tone.to_dict(),
                **exact_point(link, point),
                predicted=[float(x), float(y)],
                error_radii=float(dist / (radius**2)) ** 0.5,
            )
        )
    return out


def disjoint(data, report):
    """Find two explicit witnesses with no common unused guaranteed rejection."""
    s, _, _, readings, _ = context(data)
    seen = {t for t, *_ in readings}
    rows = report.get("cuts", [])
    for i, a in enumerate(rows):
        if choose(s, a["forced"], seen) is None:
            continue
        for j in range(i + 1, len(rows)):
            b = rows[j]
            if choose(s, b["forced"], seen) and not choose(s, meet(a["forced"], b["forced"]), seen):
                return [i, j]
    return []


def report_card(data, report):
    s, _, _, rows, _ = context(data)
    return dict(
        aliases=aliases(data, report),
        check_again=residuals(data, report),
        disjoint=disjoint(data, report),
        excluded=len(report.get("excluded", [])),
        installed_cost_us=sum(s.cost(t) for t, *_ in rows[: report["installed"]]),
        spent_us=sum(s.cost(t) for t, *_ in rows[report["installed"] :]),
        remaining_commands=s.size - len(rows),
    )
