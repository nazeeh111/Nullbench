"""Turn a pair of measured analog loop sweeps into a checked, reusable regression.

Inputs are local, passive logger exports. No hardware or network commands.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from fractions import Fraction

from nullbench.model import digest, require
from nullbench.storage import put_once
from tools.field_adc import MODEL, test
from tools.field_fixed import assess, cpp, estimate, fit, proof, round_x
from tools.field_linear import Point, propose
from tools.field_monitor import MAX_FILE, number, path_guard, read_file
from tools.field_source import encode, sha

VERSION = "nullbench-link/1"
T = MODEL["loop"]
ENDPOINTS = (0, 255)


def settings():
    return dict(
        armed=False,
        format=VERSION,
        input_bits=12,
        averaging_samples=64,
        quantity="recover the commanded integer on the same analog link",
        limit_milli=T["limit"],
        guard_milli=T["u"],
        old=list(ENDPOINTS),
        discovery="all 256 settings",
        requires=[
            "one fixed configuration for all runs",
            "independently performed sweeps",
            "declared mean-code allowance",
            "operator review of the fixture and equipment",
        ],
        action="analyze existing captures only",
    )


def sweep(raw, indices=None):
    require(0 < len(raw) <= MAX_FILE and b"\0" not in raw, "invalid recording")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    require(
        set(("code", "raw_mean")) <= set(header) and len(set(header)) == len(header) <= 32,
        "expected code,raw_mean",
    )
    a = header.index("code")
    b = header.index("raw_mean")
    data = {}
    for i, row in enumerate(reader):
        require(len(row) == len(header) and i < 256, "wrong sweep shape")
        code = number(row[a], 1000)
        require(Decimal(row[a]) * 1000 == code, "command must be an integer")
        x = number(row[b], 1000)
        require(code % 1000 == 0 and 0 <= code <= 255000 and 0 <= x <= 4095000, "invalid code")
        k = code // 1000
        require(k not in data, "duplicate command")
        data[k] = Point(k, x, code)
    expected = set(range(256)) if indices is None else set(indices)
    require(set(data) == expected, "missing or unrequested setting")
    return [data[i] for i in sorted(data)]


def identity(points):
    return digest([[v.index, v.x] for v in points])


def trim(points):
    a = points[0]
    b = points[-1]
    require(
        (a.index, b.index) == ENDPOINTS and b.x - a.x > 2 * T["u"],
        "no usable positive endpoint trim",
    )
    m = Fraction(b.y - a.y, b.x - a.x)
    c = -m * a.x
    return dict(gain=[m.numerator, m.denominator], offset=[c.numerator, c.denominator])


def errors(points, line, guard):
    m = Fraction(*line["gain"])
    c = Fraction(*line["offset"])
    return [((m * v.x + c - v.y), m * guard) for v in points]


def old_check(points, line):
    rows = errors(points, line, T["u"])
    return dict(
        endpoint_pass=all(abs(rows[k][0]) + rows[k][1] <= T["limit"] for k in (0, -1)),
        direct_misses=sum(abs(v) > T["limit"] for v, _ in rows),
        certain_misses=sum(abs(v) - w > T["limit"] for v, w in rows),
        max_direct_milli=round(max(abs(v) for v, _ in rows)),
    )


def proposal(points):
    controls = trim(points)
    selection, certificate = propose(points, **T)
    proof_row = test(selection, T)
    old = old_check(points, controls)
    valid = old["endpoint_pass"] and proof_row["status"] == "verified"
    model = fit(points, T["u"]) if valid else None
    if model is not None:
        result = assess(model, points, T["u"], False)
        require(
            result["worst_q8"] == model["training_radius_q8"] and not result["misses"],
            "unreproducible correction",
        )
    return dict(
        format=VERSION,
        armed=False,
        kind="proposal",
        configuration=settings(),
        capture=identity(points),
        trim=controls,
        initial=old,
        certificate=certificate,
        dual=proof_row,
        request=certificate["selection"] if valid else [],
        model=model,
        status="needs-repeat" if valid else "hold",
    )


def grade_model(model, points):
    verdict = assess(model, points, T["u"])
    return dict(
        worst_q8=verdict["worst_q8"], misses=verdict["misses"], passed=not verdict["misses"]
    )


def review(proposed, points):
    require(
        proposed["status"] == "needs-repeat" and proposed["capture"] != identity(points),
        "ineligible or reused capture",
    )
    keys = proposed["request"]
    actual = [points[k] for k in keys]
    dual = test(actual, T)
    old = old_check(points, proposed["trim"])
    observed = old["endpoint_pass"] and dual["status"] == "verified"
    model = proposed["model"]
    change = grade_model(model, points) if model is not None else None
    repaired = bool(observed and change and change["passed"])
    rule = None
    if observed:
        rule = dict(
            format="nullbench-link-regression/1",
            armed=False,
            prior=list(ENDPOINTS),
            additions=keys[1:-1],
            test_order=[*ENDPOINTS, *keys[1:-1]],
            settings=keys,
            requires_all=True,
            scope="screen at four settings only",
            controller=(sha(cpp(model)) if repaired else None),
            bounds=T,
        )
    return dict(
        format=VERSION,
        armed=False,
        kind="review",
        parent=digest(proposed),
        capture=identity(points),
        comparison=old,
        dual=dual,
        observed=observed,
        repair=change,
        domain=proof(model) if repaired else None,
        regression=rule,
    )


def screen(projection, measured, rows):
    rule = measured["regression"]
    require(rule and measured["parent"] == digest(projection), "unconfirmed challenge")
    require([r.index for r in rows] == rule["settings"], "wrong check settings")
    candidate = grade_model(projection["model"], rows) if rule["controller"] else None
    return dict(
        format=VERSION,
        armed=False,
        kind="screen",
        parent=digest(measured),
        capture=identity(rows),
        limited_to=rule["settings"],
        original=old_check(rows, projection["trim"]),
        affine=test(rows, T),
        corrected=candidate,
    )


def deliver(folder, assets, check):
    path_guard(folder)
    for name, body in assets.items():
        p = folder / name
        if check or p.exists() or p.is_symlink():
            require(
                p.is_file() and not p.is_symlink() and p.read_bytes() == body,
                "missing or different " + name,
            )
    if not check:
        for name, body in assets.items():
            put_once(folder / name, body)


def execute(stage, folder, first, second=None, third=None, check=False):
    """Require the proposal on disk before decoding a repeat. Recompute every prior step."""
    path_guard(folder)
    require(stage in ("fit", "verify", "screen"), "unknown step")
    require(
        (second is not None) == (stage != "fit") and (third is not None) == (stage == "screen"),
        "wrong files for stage",
    )
    first_rows = sweep(read_file(first))
    p = proposal(first_rows)
    proposal_files = {"test-plan.json": encode(p)}
    if stage == "fit":
        deliver(folder, proposal_files, check)
        return p
    deliver(folder, proposal_files, True)
    second_rows = sweep(read_file(second))
    v = review(p, second_rows)
    additions = {"review.json": encode(v)}
    if v["regression"]:
        additions["acceptance.json"] = encode(v["regression"])
        if v["regression"]["controller"]:
            additions["decoder.cpp"] = cpp(p["model"])
    deliver(folder, additions, check or stage == "screen")
    if stage == "verify":
        return v
    require(v["regression"], "no confirmed regression")
    fresh = sweep(read_file(third), p["request"])
    key = identity(fresh)
    for full in (first_rows, second_rows):
        require(key != identity([full[k] for k in p["request"]]), "original rows reused")
    next_screen = screen(p, v, fresh)
    deliver(folder, {"screen-" + key + ".json": encode(next_screen)}, check)
    return next_screen


def summarize(result):
    if result["kind"] == "proposal":
        return dict(
            stage="proposal",
            state=result["status"],
            measure_again=result["request"],
            fresh_sweep_required=result["status"] == "needs-repeat",
        )
    if result["kind"] == "review":
        return dict(
            stage="review",
            confirmed=result["observed"],
            decoder_written=bool(result["regression"] and result["regression"]["controller"]),
            original_misses=result["comparison"]["direct_misses"],
            corrected_misses=len(result["repair"]["misses"]) if result["repair"] else None,
        )
    return dict(
        stage="screen",
        scope=result["limited_to"],
        old=result["original"],
        affine=result["affine"]["status"],
        corrected=result["corrected"],
    )


def reduced(a, b):
    """Signed error of the actual endpoint-only and fixed-point methods on the evaluation sweep."""
    chosen = proposal(a)
    checked = review(chosen, b)
    require(checked["observed"] and checked["regression"]["controller"], "missing physical result")
    original = errors(b, chosen["trim"], 0)
    return dict(
        format="nullbench-field-link/1",
        armed=False,
        calibration=chosen,
        review=checked,
        endpoint_error_centi=[round(v / 10) for v, _ in original],
        fixed_error_q8=[estimate(chosen["model"], round_x(x.x)) - x.index * 256 for x in b],
    )
