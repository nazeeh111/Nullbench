"""Prepare a self-contained trace viewer. Numerical decisions always come from Python."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from zipimport import zipimporter

from nullbench.model import (
    Spec,
    Tone,
    canonical,
    decision,
    decode,
    digest,
    require,
    voltage,
)
from nullbench.search import replay
from tools.driver_policy import grade, screen
from tools.trace_cases import demo, ridge
from tools.trace_delivery import solve
from tools.trace_io import recommended, template

STUDIO = Path(__file__).resolve().parents[1] / "studio"
RADII = (0.00025, 0.0005, 0.012)


def asset(name):
    """Read application resources in either the source release or the portable zipapp."""
    if isinstance(__loader__, zipimporter):
        return __loader__.get_data(name).decode("utf-8")
    return (STUDIO.parent / name).read_text(encoding="utf-8")


def study(name):
    return decode(asset("output/trace/" + name + ".json"))


def archive_cards():
    """Compact replay of derived measurements. Never opens the upstream waveforms."""
    cards = []
    for device in study("resonance/summary")["devices"]:
        if device == "purifi":
            continue
        original = study(f"drivers/{device}/choices")["proposals"]
        journeys = study(f"resonance/{device}/search")["journeys"]
        repeated = study(f"resonance/{device}/repeat")["repeats"]
        for key, paths in sorted(journeys.items()):
            source = original[key]
            limit = source["action"]["scale"]

            def point(h, obs, limit=limit):
                return dict(
                    hz=h,
                    z=math.hypot(*obs[:2]),
                    grade=grade(obs, limit),
                    coherence=obs[2],
                    cost_us=(20000000 + h - 1) // h,
                )

            initial = [
                point(h, x) for h, x in zip(source["action"]["sites"], source["old"], strict=True)
            ]
            require(all(v["grade"] == "pass" for v in initial), "initial screen changed")
            tracks = {}
            for k, path in paths.items():
                track = [point(h, v) for h, v in path]
                if track[-1]["grade"] == "fail":
                    confirmation = {}
                    for channel, record in repeated[key].items():
                        rh = track[-1]["hz"]
                        confirmation[channel] = dict(
                            before=screen(record["before"], limit),
                            after=point(rh, record["after"][str(rh)]),
                        )
                    track[-1]["repeat"] = confirmation
                tracks[k] = track
            cards.append(
                dict(
                    device=device,
                    group=key,
                    original=initial,
                    series=tracks,
                    limit=3 * limit,
                    guard=limit / 10,
                )
            )
    require(
        len(cards) == study("resonance/summary")["transfer"]["counts"]["eligible"],
        "incomplete archive",
    )
    return cards


def calibration(data, target):
    from tools.precision import optimize, verify

    r = optimize(data, target)
    proof = verify(data, r)
    return dict(receipt=canonical(r) + "\n", audit=proof)


def panel(data, proof, dispatch):
    """Choose two demonstrably different examples. Preferences affect only the illustration."""
    pair = dispatch["disjoint"] or proof.get("pair", [])
    cuts = proof.get("cuts", [])
    if not pair:
        indices = list(range(len(cuts)))
        indices.sort(key=lambda i: cuts[i]["site"] == "reference")
        pair = indices[:2]
    return {str(i): cuts[i] for i in pair}


def plotted(data, proof, dispatch):
    """Retain individual integer samples near every proposal and witness edge."""
    points = {r["hz"] for r in data["readings"]}
    commands = recommended(proof)
    focus = set()
    for t in commands:
        focus.add(t.hz)
    choices = panel(data, proof, dispatch)
    for row in choices.values():
        for spans in row["forced"].values():
            for a, b in spans:
                focus.update([a, b, (a + b) // 2])
    s = Spec.parse(data["spec"])
    h = commands[0].hz if commands else next(iter(sorted(focus)), s.bands[0].lo)
    band = s.band(h)
    lo, hi = band.lo, band.hi
    relevant = sorted(x for x in focus if lo <= x <= hi)
    if relevant:
        left, right = relevant[0], relevant[-1]
        # A single broad interval must not hide a narrow diagnostic point.
        if right - left > max(100, h * 0.4) and commands:
            near = [x for x in relevant if abs(x - h) < max(75, h * 0.15)]
            left, right = min(near), max(near)
        padding = max(16, round(0.007 * h), round((right - left) * 0.33))
        lo, hi = max(lo, left - padding), min(hi, right + padding)
    for b in s.bands:
        steps = min(215, b.hi - b.lo)
        if steps:
            points.update(round(b.lo * (b.hi / b.lo) ** (i / steps)) for i in range(steps + 1))
        points.update([b.lo, b.hi])
    points.update(focus)
    if hi > lo:
        steps = min(580, hi - lo)
        points.update(round(lo + (hi - lo) * i / steps) for i in range(steps + 1))
    for t in commands:
        b = s.band(t.hz)
        for jump in (1, 2, 4, 8, 16, 32, 64, 128, 256):
            for x in [t.hz - jump, t.hz + jump]:
                if b.lo <= x <= b.hi:
                    points.add(x)
    axis = sorted(points)

    def curve(net):
        out = []
        for h in axis:
            try:
                gain = abs(voltage(net, h))
                out.append(round(gain, 9) if math.isfinite(gain) else None)
            except (ValueError, ZeroDivisionError, OverflowError):
                # A singular, unsampled point is a gap, never a zero voltage.
                out.append(None)
        return out

    return dict(
        axis=axis,
        zoom=[lo, hi],
        center=h,
        reference=curve(data["reference"]),
        examples=[
            dict(index=int(i), site=w["site"], values=w["values_si"], curve=curve(w["example"]))
            for i, w in choices.items()
            if w["site"] != "reference"
        ],
    )


def preview(files, hidden=None):
    data, proof, dispatch = (files[n + ".json"] for n in ("trace", "proof", "dispatch"))
    if files.get("repeat.json") and files["repeat.json"]["tests"]:
        r = files["repeat.json"]
        cuts = r["single"]["cuts"] + (r["portfolio"] or {}).get("cuts", [])
        first = r["single"]["obstruction"]
        if first is not None:
            cuts = [cuts[first]] + [v for i, v in enumerate(cuts) if i != first]
        selected = {**proof, "cuts": cuts, "fixed": {"tests": r["tests"]}}
        chart = plotted(data, selected, dispatch)
    else:
        chart = plotted(data, proof, dispatch)
    result = dict(files={k: canonical(v) + "\n" for k, v in files.items()}, plot=chart)
    if hidden is None:
        return result
    # This netlist is opened only after the decision, price and exported plans are frozen.
    require(any(digest(data) == digest(demo(r)) for r in RADII), "unexpected demonstration input")
    require(replay(files["case.json"], data["prior"], hidden)["verdict"] == "pass", "invalid pilot")
    actions = []
    s = Spec.parse(data["spec"])
    for tone in recommended(proof):
        z = voltage(hidden, tone.hz)
        control = voltage(data["reference"], tone.hz)
        g = s.recipe(tone.recipe).guard
        b = s.band(tone.hz)
        actions.append(
            dict(
                **s.describe(tone),
                real=z.real,
                imag=z.imag,
                gain=abs(z),
                reference=abs(control),
                grade=decision(b, abs(z), g),
                control_grade=decision(b, abs(control), g),
            )
        )
    result["simulation"] = dict(
        actions=actions,
        case_text=canonical({**files["case.json"], "builds": {"hidden": hidden}}) + "\n",
    )
    if any(q["grade"] == "fail" for q in actions):
        require(all(q["control_grade"] == "pass" for q in actions), "control failed")
        bad = min((Tone(x["hz"], x["recipe"]) for x in actions if x["grade"] == "fail"), key=s.key)
        trial = {**data["prior"], "added": [*data["prior"]["added"], bad.to_dict()]}
        require(
            replay(files["case.json"], trial, hidden)["verdict"] == "fail"
            and replay(files["case.json"], trial, data["reference"])["verdict"] == "pass",
            "demonstration failed",
        )
        result["simulation"]["regression"] = canonical(trial) + "\n"
    return result


@lru_cache(maxsize=1)
def demonstration():
    # A cache is only used within a single process. No personal traces enter it.
    pair = ridge()
    trials = []
    for radius in RADII:
        files = solve(demo(radius))
        panel_data = preview(files, pair[1])
        if radius != RADII[0]:
            from tools.precision import verify

            plan = study("calibration/" + ("middle" if radius == RADII[1] else "wide"))
            panel_data["calibration"] = dict(
                receipt=canonical(plan) + "\n", audit=verify(demo(radius), plan)
            )
        trials.append(panel_data)
    return trials


@lru_cache(maxsize=1)
def repairs():
    from tools.trace_review import cases

    values = {}
    for label, data, net in cases():
        files = solve(data)
        evidence = study("repairs/" + label)
        require(evidence["proof"] == digest(files["repeat.json"]), "repair proof changed")
        origin = files["proof.json"]["action"]["hz"]
        panel = preview(files)
        panel["repair"] = dict(
            label=label,
            observed_gain=abs(voltage(net, origin)),
            response=evidence["gains"],
            reference=[abs(voltage(data["reference"], q["hz"])) for q in evidence["tests"]],
        )
        values[label] = panel
    return values


def inline(value):
    # Prevent user labels from closing a data block, even for locally supplied cases.
    return canonical(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def view(files=None, *, live=False):
    if files is None and isinstance(__loader__, zipimporter):
        return asset("viewer/live.html" if live else "viewer/Trace.html")
    trials = demonstration() if files is None else [preview(files)]
    studies = dict(
        circuit=study("circuits/summary")["conditions"],
        drivers=study("resonance/summary")["transfer"],
        first=study("drivers/summary")["transfer"],
        archived=archive_cards(),
        long_records=study("long/summary"),
        bridge=study("precision/summary"),
        protocol=study("rehearsal"),
        controller={
            name: study("controller/" + name) for name in ("unit", "control", "confirmation")
        },
        repeat=study("repeat/summary"),
    )
    payload = dict(
        demo=files is None,
        live=live,
        boards=trials,
        repairs=repairs() if files is None else {},
        template=template(),
        study=studies,
    )
    html = asset("studio/trace.html")
    for mark, text in [
        ("{{CONNECT}}", "'self'" if live else "'none'"),
        ("{{STYLE}}", asset("studio/trace.css")),
        ("{{SCRIPT}}", asset("studio/trace.js")),
        ("{{DATA}}", inline(payload)),
    ]:
        require(html.count(mark) == 1, "missing viewer slot")
        html = html.replace(mark, text)
    return html
