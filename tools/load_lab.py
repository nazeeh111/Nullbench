"""Assemble the offline lab from verified solver output and local decision records."""

from __future__ import annotations

from functools import lru_cache

from nullbench.model import canonical, decode, require
from tools.load_bench import capture_index
from tools.load_plan import ROLES, parse
from tools.load_showcase import asset, drift_examples, example, session, witness


def data(name):
    return decode(asset("output/loadline/" + name + ".json"))


def window(case, job):
    intervals = job["report"]["intervals"]
    exports = []
    for entry in intervals:
        proof = {k: witness(case, entry, k) for k in ROLES}
        exports.append(
            dict(
                hz=entry["hz"],
                recipe=entry["recipe"],
                band=entry["band_ohm"],
                proof=proof,
                limits={k: entry[k]["status"] for k in ROLES},
            )
        )
    return dict(
        spec=case.spec,
        prices=job["report"]["offers"],
        intervals=exports,
        diagnostics=job["report"]["diagnostics"],
        action=job["report"]["action"],
    )


def analysis(case, job, *, record=None, simulation=False, schedule=None):
    """A user report contains only this case. No calibration claims from the demos."""
    report = job["report"]
    program = job["program"]
    return dict(
        unit=case.spec["unit"],
        status=report["status"],
        case=case.identity(),
        external=not simulation,
        legacy=report["legacy"],
        price=report["price"],
        evidence=job,
        program=program,
        window=window(case, job),
        schedule=schedule,
        blank=capture_index(program) if program else None,
        record=record,
    )


@lru_cache(None)
def demo_data():
    saved = data("rehearsal")
    labs = {}
    for name in ("resonance", "divider", "double", "unstable"):
        s, raw, n, d, step = example(name)
        case = parse(s, raw)
        job = session(case, d, step)
        result = saved.get(name)
        if result:
            require(result["program"] == job["program"], "demonstration receipt changed")
        labs[name] = analysis(case, job, record=result, simulation=True)
    sensor = drift_examples()
    require(
        all(
            abs(x - saved["sweep"][k][p]) < 1e-10
            for k, t in sensor["sweep"].items()
            for p, x in t.items()
        ),
        "drift sweep changed",
    )
    return dict(
        format="nullbench-load-lab/1",
        sensor=sensor,
        cover=saved["cover"],
        rf=data("standards"),
        iq=dict(
            reference=data("iq-choice"),
            repeat=data("iq-transfer"),
            bands=data("iq-bands"),
            plan=data("iq-suite"),
            power=data("iq-power"),
        ),
        transfer=data("transfer")["totals"],
        labs=labs,
    )


def view(current=None):
    payload = (
        demo_data()
        if current is None
        else dict(format="nullbench-load-lab/1", labs={"local": current})
    )
    html = asset("studio/loadline.html")
    for label, value in [
        ("CSS", asset("studio/loadline.css")),
        ("JS", asset("studio/loadline.js")),
        (
            "DATA",
            canonical(payload)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("&", "\\u0026"),
        ),
    ]:
        mark = "{{" + label + "}}"
        require(html.count(mark) == 1, "bad standalone markup")
        html = html.replace(mark, value)
    return html.encode()
