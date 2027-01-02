"""Bind the converter, interlock, one-loss and separate-cohort studies."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from pathlib import Path

from nullbench.model import digest, require
from tools import field_adc, field_cell, field_external, field_fixed
from tools.field_report import record, source_pair
from tools.field_source import ROOT, lock, publish, sha
from tools.field_sparse import Contract

LAST = Path("bench/field-promotions.json")
CLOSE = (
    "adc/discovery.json",
    "adc/verification.json",
    "adc/fixed.json",
    "adc/link.json",
    "cell/endpoint.json",
    "cell/portfolio.json",
    "external/discovery.json",
    "external/verification.json",
)
CODES = (
    "tools/field_fixed.py",
    "tools/field_link.py",
    "tools/field_bridge.py",
    "tools/field_charge.py",
    "tools/field_native.py",
    "tests/field-decoder.cpp",
    "instruments/field_decoder.cpp",
    "bench/field-witnesses.json",
)


def pins():
    return dict(
        format="nullbench-field-experiments/1",
        receipts={n: sha((ROOT / n).read_bytes()) for n in CLOSE},
        controls={n: sha(Path(n).read_bytes()) for n in CODES},
        external=lock(field_external.fingerprint(), "external"),
        adc=lock(field_adc.fingerprint(), "adc"),
    )


def recipe(limit, current, offer):
    require(offer["status"] == "minimum", "no certified plan")
    return dict(
        format="nullbench-current-mask/1",
        armed=False,
        required_mah=limit,
        nominal_a=current,
        settings=asdict(Contract(limit, current)),
        loss_budget=offer["dropped"],
        requires_idle_record=offer["interlock"],
        offsets=offer["offsets"],
        basis="one-based offset after the last early-screen sample",
        scope="known recordings only",
    )


def menus():
    data = record("cell", "portfolio")
    groups = []
    for group in data["shared"]:
        limit = group["limit_mah"]
        amp = group["nominal_a"]
        entries = []
        for o in group["offers"]:
            if o["status"] == "minimum":
                entries.append(
                    dict(
                        test=recipe(limit, amp, o),
                        worst_uah=o["upper_uah"],
                        one_fewer_uah=o["one_fewer_uah"],
                        lower=o["lower"],
                        deletions=o["loss_checks"],
                    )
                )
            else:
                entries.append(dict(impossible=o["example"], all_uah=o["all_uah"]))
        b = group["best_subset"]
        p = b["plan"]
        template = recipe(limit, amp, dict(**p, dropped=1, interlock=False))
        groups.append(
            dict(
                required_mah=limit,
                nominal_a=amp,
                recordings=group["discharges"],
                complete=entries,
                feasible=b["eligible"],
                partial=template,
                excluded=b["excluded"],
            )
        )
    return groups


def check_mask(plan, spec):
    if plan["status"] == "impossible":
        require(plan["all_uah"] >= spec.limit, "unexpected exclusion")
        return
    slots = plan["offsets"]
    require(
        plan["status"] == "minimum"
        and slots == sorted(set(slots))
        and all(type(n) is int and n > 0 for n in slots)
        and len(slots) == plan["lower"]
        and plan["upper_uah"] < spec.limit,
        "unsupported price",
    )
    require(
        (not slots and plan["one_fewer_uah"] is None)
        or (slots and plan["one_fewer_uah"] >= spec.limit),
        "missing lower bound",
    )


def check_extensions():
    endpoint = record("cell", "endpoint")
    portfolio = record("cell", "portfolio")
    grade = record("cell")
    prune = record("cell", "prune")
    require(
        endpoint["reference"] == digest(grade) and portfolio["reference"] == digest(prune),
        "unknown calibration",
    )
    refs = {(c["cell"], b["first"]): b for c in prune["cases"] for b in c["blocks"]}
    records = set()
    for group in portfolio["blocks"]:
        key = (group["cell"], group["first"])
        require(
            key not in records
            and key in refs
            and group["sequence"] == [x["sequence"] for x in refs[key]["trials"]],
            "different block",
        )
        records.add(key)
        chosen = Contract(group["limit_mah"], group["nominal_a"])
        require(len(group["offers"]) == 4, "incomplete menu")
        for i, plan in enumerate(group["offers"]):
            require(
                (plan["interlock"], plan["dropped"]) == (bool(i // 2), i % 2), "misplaced condition"
            )
            check_mask(plan, chosen)
        first = group["offers"][0]
        trials = refs[key]["trials"]
        require(
            (first["status"] == "impossible") == any(not t["reject"] for t in trials),
            "wrong coverage",
        )
        if first["status"] == "minimum":
            require(first["lower"] == max(t["samples"] for t in trials), "different relaxation")
    require(records == set(refs), "changed coverage")
    for group in portfolio["shared"]:
        spec = Contract(group["limit_mah"], group["nominal_a"])
        for plan in group["offers"]:
            check_mask(plan, spec)
        partial = group["best_subset"]
        check_mask(partial["plan"], spec)
        require(
            partial["eligible"] + len(partial["excluded"]) == group["discharges"],
            "unreported exclusions",
        )
    for i, r in enumerate(portfolio["summary"]):
        items = [g["offers"][i] for g in portfolio["blocks"]]
        require(
            dict(Counter(x["status"] for x in items)) == r["counts"]
            and sum(x["loss_checks"] for x in items) == r["loss_checks"],
            "unverified portfolio",
        )
    checks = [(g["cell"], x) for g in endpoint["cohort"] for x in g["blocks"]]
    require(
        len(checks) == len(records) and {(k, v["first"]) for k, v in checks} == records,
        "different endpoints",
    )
    for kind in ("battery", "charger", "pair", "typical_profile"):
        passed = [(k, v) for k, v in checks if v[kind] == 3]
        require(
            len(passed) == endpoint["summary"][kind + "_blocks"]
            and len({k for k, v in passed}) == endpoint["summary"][kind + "_cells"],
            "different charge filter",
        )


def new_units():
    d, v = source_pair("external")
    expected = lock(field_external.fingerprint(), "external")
    require(
        expected == d["lock"] == v["lock"]
        and v["totals"] == field_external.summary(d["cases"], v["results"]),
        "mismatched external analysis",
    )
    masks = field_external.policies()
    details = []
    calibration = {r["source"] for r in record("cell", "discovery")["records"]}
    for n, entry, outcome in zip(field_external.COHORT, d["cases"], v["results"], strict=True):
        unit = field_cell.series_name(n)
        require(
            entry["cell"] == outcome["cell"] == unit and entry["source"] not in calibration,
            "wrong new cell",
        )
        flags = timers = matches = good = 0
        for start, group in zip(entry["calls"], outcome["blocks"], strict=True):
            runs = group["evidence"]
            require(
                len(runs) == 3
                and start["signature"] == runs[0]["signature"]
                and start["status"] == runs[0]["mask"]["status"],
                "moved follow-ups",
            )
            flags += start["status"] == "flag"
            good += all(r["battery"] == "pass" and r["agrees"] for r in runs)
            if group["confirmed"]:
                require(
                    len({r["signature"] for r in runs}) == 3
                    and all(
                        r["mask"]["status"] == "flag"
                        and r["mask"]["upper_uah"] < entry["limit_mah"] * 1000
                        and r["battery"] == "fail"
                        and r["agrees"]
                        for r in runs
                    ),
                    "incomplete repeat evidence",
                )
                matches += 1
                timers += all(
                    r["mask"]["ms"] * entry["nominal_a"] * 105 * 1002
                    <= (entry["limit_mah"] - 1) * 360000000
                    for r in runs
                )
        details.append(
            dict(
                cell=unit,
                flags=flags,
                confirmed=matches,
                timer_only=timers,
                three_pass_readbacks=good,
                settings=len(masks[entry["nominal_a"]]),
            )
        )
    return dict(totals=v["totals"], cells=details)


def conversion():
    d, v = source_pair("adc")
    require(lock(field_adc.fingerprint(), "adc") == d["lock"] == v["lock"], "wrong ADC experiment")
    real = record("adc", "link")
    board = record("adc", "fixed")
    require(
        real["calibration"]["model"] == board["model"]
        and board["full"] == field_fixed.proof(board["model"]),
        "different decoder",
    )
    require(
        field_fixed.cpp(board["model"]) == Path("instruments/field_decoder.cpp").read_bytes(),
        "native decoder differs",
    )
    for name, item in d["plans"].items():
        target = v["results"][name]
        require(item["file"] != target["file"], "same acquisition")
        for values in (item["independent"], target["test"]):
            require(
                values["status"] == "verified"
                and values["decisive"]
                and values["recoverable_triples"] == 0
                and values["fittable_pairs"] == 6
                and len(values["subsets_milli"]) == 4
                and min(values["subsets_milli"])
                == values["minimum_milli"]
                > field_adc.MODEL[name]["limit"],
                "unsupported four-point test",
            )
    c3 = v["results"]["c3"]["alias"]
    require(
        c3["identical_means"]
        and (max(c3["target_uv"]) - min(c3["target_uv"]) - 4000) // 2
        == c3["minimum_error_uv"]
        > 25000,
        "inconsistent converter collision",
    )
    a = real["review"]
    require(
        real["armed"] is False
        and a["parent"] == digest(real["calibration"])
        and a["observed"]
        and a["comparison"]["endpoint_pass"]
        and a["regression"]["controller"] == board["native"]
        and len(real["endpoint_error_centi"]) == len(real["fixed_error_q8"]) == 256
        and a["repair"]["passed"]
        and max(map(abs, real["fixed_error_q8"])) == board["replay"][0]["worst_q8"],
        "unreproduced link",
    )
    return dict(
        initial=a["comparison"],
        settings=a["regression"]["settings"],
        loss=a["dual"]["subsets_milli"],
        collision=c3,
        domains=board["full"],
        guarded=board["replay"],
    )


def build():
    check_extensions()
    return dict(
        format="nullbench-field-replication/1",
        armed=False,
        inputs=pins(),
        endpoint=record("cell", "endpoint")["summary"],
        portfolio=record("cell", "portfolio")["summary"],
        transfer=new_units(),
        converter=conversion(),
    )


def review():
    publish(LAST, build(), True)
