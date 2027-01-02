"""Offline consistency of the timing study, its configuration controls and follow-up."""

from __future__ import annotations

from nullbench.model import digest, require
from tools import (
    field_contrast,
    field_gate,
    field_intervention,
    field_motion,
    field_phasecheck,
    field_readback,
    field_repair,
    field_ring_audit,
    field_rotation,
    field_schedule,
)
from tools.field_report import record, source_pair
from tools.field_source import lock


def verify_step(step):
    for v in step["result"]:
        if "minimum" not in v:
            require(v["status"] in ("high", "low"), "unexpected stationary outcome")
            continue
        lo, hi = v["minimum"], v["maximum"]
        require(
            0 <= lo <= hi <= 24
            and v["status"] == ("moves" if lo > 5 else "within-band" if hi <= 5 else "unresolved"),
            "bad response",
        )
        for label, y in [("closest", lo), ("furthest", hi)]:
            d, g = v[label]
            require(
                g in step["shifts"] and abs(field_motion.wrap(d - g)) == y,
                "incorrect clock witness",
            )
    require(
        step["shifts"]
        and step["references"] >= step["required"] >= 3
        and not step["unsupported"]
        and not step["unresolved_controls"]
        and step["settled"] == all(v["status"] != "unresolved" for v in step["result"]),
        "missing reference",
    )


def check_response():
    a, b = source_pair("contrast")
    e = record("contrast", "extension")
    j = record("contrast", "sensitivity")
    require(
        a["lock"] == b["lock"] == lock(field_contrast.fingerprint(), "contrast")
        and a["plan"] == field_motion.plan()
        and e["lock"] == lock(field_rotation.fingerprint(), "next")
        and e["original"] == digest(a)
        and j["parent"] == digest(e),
        "different paired study",
    )
    units = [p for s in a["cases"].values() for p in s.values()] + [b["control"]]
    require(
        len(units) == 13 and len({k for v in units for k in v["source"]}) == 26, "reused capture"
    )
    for v in units:
        trial = v["report"]
        for step in [*trial["steps"], trial["full"]]:
            verify_step(step)
        step = trial["steps"][-1]
        require(
            trial["contract"] == digest(a["plan"])
            and step["settled"] == trial["full"]["settled"] == (trial["action"] == "review")
            and trial["bytes"] == 16 * len(step["positions"])
            and not any(x["settled"] for x in trial["steps"][:-1]),
            "bad stopping point",
        )
    require(
        b["control"]["static"] == [10, 12]
        and [q["minimum"] for q in b["control"]["report"]["steps"][0]["result"]] == [14, 14],
        "configuration control changed",
    )
    case = e["channels"]["6"]["first"]
    follow = case["follow"]
    verify_step(follow["decision"])
    t = j["target"]
    require(
        case["bytes"] == 96
        and case["extra"] == 1
        and follow["status"] == "resolved"
        and follow["queries"] == [dict(lane=15, setting=0, offset=6, erased=False)]
        and follow["plans"][0]["proof"]["cost"] == 3
        and t["first"] == [5, 15]
        and t["extended"] == [6, 14]
        and t["independent_origin"][2]["interval"] == [6, 14]
        and t["independent_origin"][3]["interval"] == [5, 15]
        and [q["required_jitter"] for q in t["alternative"]] == [1, 1]
        and sum(j["branches"].values()) == 257,
        "incorrect ambiguity analysis",
    )
    require(
        sum(r["outcomes"].get("review", 0) for r in e["channels"].values()) == 144
        and e["channels"]["6"]["outcomes"] == {"resolved": 48}
        and j["shift_checks"] == 48,
        "changed alignment study",
    )


def audit():
    d, v = source_pair("timing")
    version, fix = field_repair.version()
    require(
        d["lock"] == v["lock"] == version
        and v["comparison"] == fix
        and d["plan"] == v["same_plan"] == field_gate.settings()
        and d["theorem"] == field_intervention.universal(d["plan"]["offsets"])
        and d["counter"]
        == v["counter"]
        == dict(
            phase_events=12800,
            paths=4,
            discovery=64,
            quiet_windows=8,
            mean_checks=100,
            wrong_path=0,
            missing_events=0,
        ),
        "wrong experiment",
    )
    for s, high, low in [
        (d["full"], {10, 12}, set()),
        (v["supplementary"], {10, 12}, {9}),
        (v["repaired"], set(), set()),
    ]:
        n = s["acquisition"]["points"]
        for key, row in s["census"].items():
            mode = "high" if int(key) in high else "low" if int(key) in low else "switching"
            require(
                row[mode] == n
                and s["booked"]["returns"][key] == mode
                and s["windows"]["failed"] == s["switching"]["outside_envelope"] == 0,
                "changed gate",
            )
    require(field_readback.audit(record("timing", "native")) == 29062464, "different alignments")
    field_schedule.audit()
    field_phasecheck.audit()
    field_ring_audit.audit()
    check_response()
    return 11


if __name__ == "__main__":
    print("Reviewed", audit(), "records")
