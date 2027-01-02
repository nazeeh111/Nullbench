"""Price a passive logger test, or replay its frozen mask on another trace."""

from __future__ import annotations

import csv
import io
from dataclasses import asdict

from nullbench.model import digest, require
from tools.field_monitor import MAX_FILE, number
from tools.field_source import sha
from tools.field_sparse import Contract, Event, apply, estimate, plan

FORMAT = "nullbench-discharge-plan/1"
COLUMNS = ("Time", "Voltage_measured", "Current_measured")
PATCH = "nullbench-current-mask/1"
IDLE_UA = 70000


def policy(item):
    require(
        type(item) is dict
        and item.get("format") == FORMAT
        and item.get("armed") is False
        and item.get("minimum_proved") is True,
        "expected a disarmed proven mask",
    )
    contract = Contract(item["required_mah"], item["nominal_a"])
    selected = item["indices"]
    require(
        type(selected) is list
        and len(selected) <= 50000
        and all(type(i) is int and 0 < i <= 50000 for i in selected)
        and selected == sorted(set(selected))
        and type(item["minimum"]) is int
        and len(selected) == item["minimum"],
        "invalid acquisition mask",
    )
    require(digest(item.get("settings")) == digest(asdict(contract)), "unsupported guard")
    return contract, tuple(selected)


def logged(raw, contract, mask=None, *, relative=False, allow_loss=False):
    """Use current measurements after screening only at purchased indices.

    Unknown columns never provide an acceptance verdict. The input must
    already be qualified for the stated fixture and timebase assumptions.
    """
    require(type(raw) is bytes and 0 < len(raw) <= MAX_FILE and b"\0" not in raw, "bad CSV")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    head = next(reader, [])
    require(
        len(head) == len(set(head)) and set(COLUMNS) <= set(head) and len(head) <= 32,
        "expected " + ",".join(COLUMNS),
    )
    ix = [head.index(s) for s in COLUMNS]
    wanted = None if mask is None else set(mask)
    start = early = None
    t = []
    v = []
    x = []
    for j, row in enumerate(reader):
        require(len(row) == len(head) and j < 50000, "bad capture shape")
        ts, volts, amps = [row[k] for k in ix]
        t.append(number(ts, 1000))
        v.append(number(volts, 1000000))
        require(
            (t[0] == 0 if j == 0 else 0 < t[j] - t[j - 1] <= 45000) and 500000 <= v[j] <= 4350000,
            "bad timestamp or terminal sample",
        )
        index = j - early if relative and early is not None else j
        needed = early is None or wanted is None or index in wanted
        if allow_loss and early is not None and not amps:
            needed = False
        # The archived current convention is negative during discharge.
        i = -number(amps, 1000000) if needed else None
        x.append(i)
        if j == 0:
            require(4000000 <= v[0] <= 4320000 and abs(i) <= 50000, "initial state failed")
        if start is None:
            if i > 500000:
                require(0 < j <= 8 and t[j] <= 65000, "late or missing load")
                start = j
            else:
                require(abs(i) <= 50000 and j < 8, "bad idle response")
                continue
        if needed:
            require(
                abs(i - contract.nominal_a * 1000000) <= 85000
                and i <= contract.ceiling + contract.current_ua,
                "load outside the declared envelope",
            )
        if early is None:
            require(3000000 <= v[j] <= 4330000, "early load screen failed")
            if t[j] >= t[start] + 30000:
                early = j
            continue
        if v[j] + contract.voltage_uv < contract.endpoint_uv:
            require(j >= 4, "incomplete trace")
            event = Event(tuple(t), start, early, v[j])
            event.validate(contract)
            return event, tuple(x)
    require(early is not None, "missing early screen")
    return None


def replay_portfolio(raw, recipe, idle_record):
    require(recipe["format"] == PATCH and recipe["armed"] is False, "unknown mask format")
    spec = Contract(recipe["required_mah"], recipe["nominal_a"])
    require(digest(recipe["settings"]) == digest(asdict(spec)), "wrong portfolio settings")
    limits = recipe["loss_budget"]
    idle = recipe["requires_idle_record"]
    offsets = recipe["offsets"]
    require(
        type(limits) is int
        and limits in (0, 1)
        and type(idle) is bool
        and type(offsets) is list
        and len(offsets) <= 50000
        and all(type(i) is int and 1 <= i < 50000 for i in offsets)
        and sorted(set(offsets)) == offsets,
        "bad measurement indices",
    )
    require(
        idle == (idle_record is not None),
        "supply the independent idle record only for an interlocked mask",
    )
    acquired = logged(raw, spec, offsets, relative=True, allow_loss=limits > 0)
    reply = dict(
        format="nullbench-current-retest/1",
        armed=False,
        prior=digest(recipe),
        capture=sha(raw),
        basis="conditional on the stated fixture, initial charge and externally enforced current bounds",
    )
    if acquired is None:
        return dict(**reply, status="hold", reason="no guarded low-voltage event")
    event, readings = acquired
    values = {i: v for i, v in enumerate(readings) if i >= event.start and v is not None}
    intended = [event.early + j for j in offsets if event.early + j < len(event.time)]
    missing = [i for i in intended if i not in values]
    require(len(missing) <= limits, "current losses exceed the plan")
    delay = 0
    if idle:
        require(
            type(idle_record) is dict
            and idle_record.get("format") == "nullbench-idle/1"
            and idle_record["capture"] == sha(raw)
            and type(idle_record["max_ua"]) is int
            and 0 <= idle_record["max_ua"] <= IDLE_UA
            and type(idle_record["through_ms"]) is int
            and event.time[event.start - 1] <= idle_record["through_ms"] < event.time[event.start],
            "missing or misaligned idle attestation",
        )
        delay = event.time[event.start - 1]
        reply["idle_record"] = digest(idle_record)
    upper = estimate(spec, event, values, idle_ms=delay)
    return dict(
        **reply,
        upper_uah=upper,
        status="conditional-shortfall" if upper < spec.limit else "hold",
        scheduled=len(intended),
        missing=missing,
        idle_ms=delay,
    )


def evaluate(raw, *, limit=None, amperes=None, frozen=None, idle_record=None):
    if frozen is not None:
        require(limit is None and amperes is None, "cannot change a saved plan")
        if frozen.get("format") == PATCH:
            return replay_portfolio(raw, frozen, idle_record)
        spec, mask = policy(frozen)
    else:
        require(
            type(limit) is int and type(amperes) is int,
            "give both --limit-mah and --nominal-a or a saved --reuse plan",
        )
        spec = Contract(limit, amperes)
        mask = None
    require(idle_record is None, "unrequested idle attestation")
    result = dict(
        format=FORMAT,
        armed=False,
        required_mah=spec.limit_mah,
        nominal_a=spec.nominal_a,
        settings=asdict(spec),
        source_sha256=sha(raw),
        prior=digest(frozen) if frozen is not None else None,
        basis="conditional on independently validated fixture, charge state and current ceiling",
        scope="one sampled trace",
        status="hold",
        minimum_proved=False,
    )
    acquired = logged(raw, spec, mask)
    if acquired is None:
        return dict(**result, reason="no guarded low-voltage event")
    event, samples = acquired
    result.update(event_ms=event.time[-1], terminal_uv=event.terminal_uv, pulse_end=event.early)
    if mask is None:
        offer = plan(spec, event, samples)
        result.update(
            minimum=offer["samples"] if offer["reject"] else None,
            minimum_proved=offer["reject"],
            indices=offer["selected"],
            one_fewer_uah=offer["best_shorter_uah"],
            available=offer["available"],
            before_uah=offer["before_uah"],
        )
    else:
        offer = apply(spec, event, samples, mask)
        result.update(indices=list(mask))
    result.update(
        status="conditional-shortfall" if offer["reject"] else "hold",
        paid=offer["samples"],
        upper_uah=offer["upper_uah"],
    )
    return result
