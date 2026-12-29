"""A single bounded SCPI profile for a passive two-channel transfer test.

No discovery, raw command passthrough, automatic retry or general instrument
control. All settings are computed from verified integer tones.
"""

from __future__ import annotations

import datetime as dt
import gzip
import ipaddress
import math
import re
import socket
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from .agent import MAX_CALLS, Reading, Session
from .model import (
    Tone,
    canonical,
    decode,
    digest,
    number,
    read,
    require,
    save,
    slug,
    solve,
)
from .plan import FS, PEAK_V, N, acquisition, configuration, verify_plan

PORT = 5000
MAX_LINE = 1_048_576
MAX_RECORDS = 80
NETWORKS = [ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]
APPROVAL = "exclusive, isolated, current-limited, passive, common ground, LV jumpers, output disconnected from power"
KEYS = {
    "lab",
    "operator",
    "asset",
    "dut",
    "role",
    "host",
    "idn",
    "board",
    "board_id",
    "firmware",
    "fixture",
    "calibration",
    "valid_until",
    "ratio_re",
    "ratio_im",
    "systematic",
    "approval",
    "plan",
}


def validate(plan, profile, live=True, today=None):
    s, tests = verify_plan(plan)
    require(
        profile.keys() == KEYS and profile["plan"] == plan["id"], "profile fields or plan mismatch"
    )
    for k in ("lab", "operator", "asset", "dut", "fixture", "calibration"):
        slug(profile[k])
    require(profile["role"] in ("control", "dut"), "control or dut required")
    require(profile["approval"] == APPROVAL, "review the passive fixture checklist")
    require(type(profile["host"]) is str, "host must be a numeric address string")
    ip = ipaddress.ip_address(profile["host"])
    require(
        any(ip in n for n in NETWORKS) if live else ip.is_loopback,
        "fixed private IPv4 required for live operation",
    )
    require(
        re.fullmatch(r"STEMlab 125-14 v1\.\d+", profile["board"]),
        "profile is for original 125-14 only",
    )
    require(re.fullmatch(r"(?:[0-9]|1[0-5])", profile["board_id"]), "invalid board ID")
    require(re.fullmatch(r"2\.\d\d-\d{2,5}", profile["firmware"]), "pin the exact OS 2.xx build")
    require(
        isinstance(profile["idn"], str)
        and 3 <= len(profile["idn"]) <= 150
        and profile["idn"].isprintable(),
        "pin the identification reply",
    )
    if live:
        require(
            all(
                not str(profile[k]).lower().startswith(("demo", "replace", "unknown", "mock"))
                for k in ("lab", "operator", "asset", "dut", "calibration", "fixture", "idn")
            ),
            "replace demonstration metadata",
        )
    expiry = dt.date.fromisoformat(profile["valid_until"])
    require(expiry >= (today or dt.datetime.now(dt.timezone.utc).date()), "expired calibration")
    number(profile["ratio_re"], 0.95, 1.05)
    number(profile["ratio_im"], -0.05, 0.05)
    number(profile["systematic"], 0.0001, 0.05)
    extra = (
        plan.get("max_calls", MAX_CALLS) * max(x.records for x in s.recipes)
        if plan["mode"] == "adaptive"
        else 0
    )
    require(
        sum(s.recipe(t.recipe).records for t in tests) + extra <= MAX_RECORDS,
        "split the capture into bounded plans",
    )
    require(s.settle_cycles <= 100, "this fixture supports up to 100 settling cycles")
    return s, tests


def arm_code(plan, profile):
    validate(plan, profile)
    return "ARM-" + digest([plan, profile])[:16]


class TCP:
    """Each response is a single bounded CRLF-terminated line."""

    def __init__(self, profile):
        self.sock = socket.create_connection((profile["host"], PORT), timeout=3.0)
        self.reader = self.sock.makefile("rb")

    def transact(self, command):
        self.sock.sendall((command + "\r\n").encode("ascii"))
        if command.endswith("?"):
            raw = self.reader.readline(MAX_LINE + 1)
            require(
                len(raw) <= MAX_LINE and raw.endswith(b"\r\n"), "partial or oversized SCPI line"
            )
            return raw[:-2].decode("ascii").strip()

    def close(self):
        try:
            self.reader.close()
        finally:
            self.sock.close()

    pause = staticmethod(time.sleep)


class Recorder:
    def __init__(self, transport):
        self.io = transport
        self.events = []

    def send(self, cmd):
        answer = self.io.transact(cmd)
        self.events.append([cmd, answer])
        if cmd.endswith("?"):
            require(isinstance(answer, str) and 0 < len(answer) <= MAX_LINE, "missing SCPI reply")
        else:
            require(answer is None, "unexpected reply to write")
        return answer

    def expect(self, cmd, expected):
        answer = self.send(cmd)
        require(answer == expected, f"{cmd} unexpected readback {answer[:120]}")

    def numeric(self, cmd, expected, tolerance=0.0):
        value = float(self.send(cmd))
        require(
            math.isfinite(value) and abs(value - expected) <= tolerance,
            f"{cmd} outside expected range",
        )

    def rest(self, delay):
        self.io.pause(delay)


def check_idle(io, profile):
    # No reset or mutating command before these reads. Even the error queue
    # is counted rather than consumed.
    for command, key in [
        ("*IDN?", "idn"),
        ("SYST:BRD:NAME?", "board"),
        ("SYST:BRD:ID?", "board_id"),
        ("SYST:VERS?", "firmware"),
    ]:
        io.expect(command, profile[key])
    io.expect("OUTPUT1:STATE?", "OFF")
    io.expect("OUTPUT2:STATE?", "OFF")
    io.numeric("SYST:ERR:COUN?", 0)


def samples(line):
    require(line.startswith("{") and line.endswith("}"), "expected ASCII buffer in braces")
    fields = line[1:-1].split(",")
    require(len(fields) == N, "short or extra waveform samples")
    a = [float(x) for x in fields]
    require(all(math.isfinite(x) and abs(x) < 0.94 for x in a), "non-finite or clipped trace")
    return a


def buffers(io, delay):
    io.send("ACQ:START")
    io.rest(delay)
    io.send("ACQ:TRIG NOW")
    for command, ready, waiting in [("ACQ:TRIG:STAT?", "TD", "WAIT"), ("ACQ:TRIG:FILL?", "1", "0")]:
        for _ in range(64):
            v = io.send(command)
            if v == ready:
                break
            require(v == waiting, "unexpected acquisition state")
            io.rest(0.005)
        else:
            raise TimeoutError("instrument did not complete capture")


def read_channels(io):
    a = samples(io.send("ACQ:SOUR1:DATA?"))
    b = samples(io.send("ACQ:SOUR2:DATA?"))
    io.numeric("SYST:ERR:COUN?", 0)
    return a, b


def configure(io, p):
    io.expect("OUTPUT1:STATE?", "OFF")
    io.expect("OUTPUT2:STATE?", "OFF")
    for c in configuration(p):
        io.send(c)
    for cmd, expected in [
        ("OUTPUT1:STATE?", "OFF"),
        ("OUTPUT2:STATE?", "OFF"),
        ("ACQ:DATA:FORMAT?", "ASCII"),
        ("ACQ:DATA:UNITS?", "VOLTS"),
        ("ACQ:SOUR1:GAIN?", "LV"),
        ("ACQ:SOUR2:GAIN?", "LV"),
        ("SOUR1:FUNC?", "SINE"),
        ("SOUR1:TRIG:SOUR?", "INT"),
        ("SOUR1:BURS:STAT?", "BURST"),
    ]:
        io.expect(cmd, expected)
    for cmd, x, tol in [
        ("ACQ:DEC:Factor?", p["decimation"], 0),
        ("ACQ:TRIG:DLY?", 0, 0),
        ("SOUR1:VOLT?", PEAK_V, 0.001),
        ("SOUR1:VOLT:OFFS?", 0, 0.001),
        ("SOUR1:FREQ:FIX?", p["hz"], 0.05),
        ("SOUR1:BURS:NCYC?", p["burst_cycles"], 0),
        ("SOUR1:BURS:NOR?", 1, 0),
        ("SOUR1:BURS:INITValue?", 0, 0.001),
        ("SOUR1:BURS:LASTValue?", 0, 0.001),
        ("SYST:ERR:COUN?", 0, 0),
    ]:
        io.numeric(cmd, x, tol)


def acquire(io, p, quiet=False):
    configure(io, p)
    try:
        if not quiet:
            io.send("OUTPUT1:STATE ON")
            io.expect("OUTPUT1:STATE?", "ON")
            io.send("SOUR1:TRIG:INT")
            io.rest(p["settle_s"])
        buffers(io, p["buffer_s"])
    finally:
        # Try shutdown even if enabling raised after the command left the host.
        # No retry of an uncertain burst. A disconnected instrument cannot
        # acknowledge OFF, so the run remains incomplete.
        try:
            io.send("OUTPUT1:STATE OFF")
        finally:
            io.send("ACQ:STOP")
        io.expect("OUTPUT1:STATE?", "OFF")
        io.expect("OUTPUT2:STATE?", "OFF")
    return read_channels(io)


def phasor(x, cs, sn):
    # Least squares with a DC column. No integer-period assumption.
    def dot(a, b):
        return math.fsum(p * q for p, q in zip(a, b))

    mat = [
        [dot(cs, cs), dot(cs, sn), sum(cs)],
        [dot(cs, sn), dot(sn, sn), sum(sn)],
        [sum(cs), sum(sn), len(cs)],
    ]
    a, b, dc = solve(mat, [dot(cs, x), dot(sn, x), sum(x)])
    residual = math.sqrt(
        math.fsum((v - a * c - b * s - dc) ** 2 for v, c, s in zip(x, cs, sn)) / len(x)
    )
    return complex(a, -b), dc, residual


def reduce_record(ch1, ch2, p, profile):
    require(len(ch1) == len(ch2) == N, "wrong waveform length")
    w = math.tau * p["hz"] * p["decimation"] / FS
    cs = [math.cos(w * i) for i in range(N)]
    sn = [math.sin(w * i) for i in range(N)]
    a, da, ea = phasor(ch1, cs, sn)
    b, db, eb = phasor(ch2, cs, sn)
    require(0.012 <= abs(a) <= 0.16 and abs(b) < 0.80, "signal missing or amplitude out of profile")
    require(abs(da) < 0.015 and abs(db) < 0.015, "unexpected DC bias")
    require(
        ea <= 0.025 * abs(a) and eb <= 0.025 * max(abs(b), 0.25 * abs(a)),
        "excessive non-sinusoidal residual",
    )
    z = b / a / complex(profile["ratio_re"], profile["ratio_im"])
    # Compare the first and last half separately to catch unsettled ringing.
    halves = []
    for sl in (slice(None, N // 2), slice(N // 2, None)):
        aa = phasor(ch1[sl], cs[sl], sn[sl])[0]
        bb = phasor(ch2[sl], cs[sl], sn[sl])[0]
        require(abs(aa) > 0.01, "intermittent reference")
        halves.append(bb / aa)
    require(abs(halves[0] - halves[1]) < 0.008, "nonstationary response")
    return z, dict(
        input_v=abs(a),
        output_v=abs(b),
        in_residual=ea,
        out_residual=eb,
        drift=abs(halves[0] - halves[1]),
    )


def run_protocol(plan, profile, transport):
    s, tests = verify_plan(plan)
    io = Recorder(transport)
    check_idle(io, profile)
    # Verify the device is passive and quiet before any stimulus.
    idle = acquire(io, acquisition(s, tests[0]), quiet=True)
    require(max(max(map(abs, x)) for x in idle) < 0.02, "fixture is already driven")
    history = set()
    details = []

    def measure(t):
        p = acquisition(s, t)
        zs = []
        fits = []
        for _ in range(p["records"]):
            a, b = acquire(io, p)
            raw_id = digest([a, b])
            require(raw_id not in history, "repeated buffer, possible stale acquisition")
            history.add(raw_id)
            z, fit = reduce_record(a, b, p, profile)
            fits.append({**fit, "waveform_id": raw_id})
            zs.append(z)
        center = sum(zs) / len(zs)
        spread = max(abs(x - center) for x in zs)
        require(spread < 0.02, "inconsistent replicates")
        # This is a guard envelope, not a statistical confidence interval.
        guard = max(p["guard"], profile["systematic"] + spread + max(q["drift"] for q in fits))
        require(guard <= 0.075, "measurement uncertainty too large")
        x = Reading(t, center.real, center.imag, guard)
        details.append({**x.message(s), "fits": fits})
        return x

    if plan["mode"] == "adaptive":
        # Each fixed measurement is a prerequisite and is also made available
        # to the policy. It may spend only after every installed check passes.
        installed = replace(s, legacy=tuple(tests))
        state = Session(installed, measure, max_calls=plan.get("max_calls", MAX_CALLS)).run()
        outcome = state["outcome"]
    else:
        for t in tests:
            measure(t)

        def grade(rows):
            return (
                "fail"
                if any(q["verdict"] == "fail" for q in rows)
                else "pass"
                if all(q["verdict"] == "pass" for q in rows)
                else "uncertain"
            )

        old = grade(details[: len(s.legacy)])
        after = grade(details)
        outcome = "legacy_blocked" if old != "pass" else "witness" if after == "fail" else after
    check_idle(io, profile)
    return {"outcome": outcome, "readings": details}, io.events


class Replay:
    """Read actual recorded query traffic. A derived verdict is never an input."""

    def __init__(self, events):
        self.events = iter(events)

    def transact(self, command):
        item = next(self.events, None)
        require(
            item and len(item) == 2 and item[0] == command, "capture does not match SCPI protocol"
        )
        return item[1]

    def pause(self, delay):
        pass


def same_reduction(a, b):
    """Allow last-bit libm differences only in real numbers. Decisions stay exact."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same_reduction(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same_reduction(x, y) for x, y in zip(a, b))
    if isinstance(a, float):
        return math.isclose(a, b, rel_tol=1e-11, abs_tol=1e-12)
    return a == b


def inspect_capture(path):
    path = Path(path)
    marker = read(path / "intent.json")
    result = read(path / "result.json")
    require(result["intent"] == digest(marker), "capture intent mismatch")
    require(marker["source"] in ("synthetic", "instrument"), "unrecognized source")
    plan, profile = marker["plan"], marker["profile"]
    day = dt.date.fromisoformat(marker["day"])
    validate(plan, profile, marker["source"] == "instrument", day)
    with gzip.open(path / "traffic.json.gz", "rb") as f:
        raw = f.read(130_000_001)
    require(len(raw) < 130_000_001, "capture too large")
    events = decode(raw)
    require(digest(events) == result["traffic"], "traffic changed")
    replay = Replay(events)
    actual, _ = run_protocol(plan, profile, replay)
    require(next(replay.events, None) is None, "unexpected extra traffic")
    require(same_reduction(actual, result["derived"]), "reported result disagrees with raw replay")
    return marker, result


def capture(plan, profile, out, *, arm=None, fixture=None):
    live = fixture is None
    out = Path(out)
    if out.exists():
        # Resuming a completed job is read-only. An interrupted one stays blocked.
        require(
            (out / "result.json").is_file(),
            "incomplete capture, verify device state and use a fresh run ID",
        )
        old, receipt = inspect_capture(out)
        require(
            digest(old["plan"]) == digest(plan)
            and old["profile"] == profile
            and old["source"] == ("instrument" if live else "synthetic"),
            "run ID already in use",
        )
        return receipt
    validate(plan, profile, live)
    if live:
        require(arm == arm_code(plan, profile), "local arming code required")
    intent = dict(
        source="instrument" if live else "synthetic",
        plan=plan,
        profile=profile,
        day=dt.datetime.now(dt.timezone.utc).date().isoformat(),
    )
    out.mkdir(parents=True, exist_ok=False)
    save(out / "intent.json", intent)
    require(digest(read(out / "intent.json")) == digest(intent), "intent readback failed")
    with closing(TCP(profile) if live else fixture) as transport:
        derived, events = run_protocol(plan, profile, transport)
    with gzip.GzipFile(
        filename=str(out / "traffic.json.gz"), mode="wb", mtime=0, compresslevel=3
    ) as f:
        f.write(canonical(events).encode("ascii"))
    receipt = {"intent": digest(intent), "traffic": digest(events), "derived": derived}
    save(out / "result.json", receipt)
    return inspect_capture(out)[1]


def confirm(captures):
    """Require two lab/control pairs and the same added failure on the same DUT.

    Independence metadata are lab attestations, not remote authentication.
    Synthetic traces cannot be promoted by this path.
    """
    require(len(captures) == 4, "two control and two DUT runs required")
    entries = [inspect_capture(p) for p in captures]
    require(
        all(m["source"] == "instrument" for m, r in entries),
        "synthetic captures cannot establish replication",
    )
    require(len({m["plan"]["id"] for m, r in entries}) == 1, "plans differ")
    require(len({r["traffic"] for m, r in entries}) == 4, "duplicate acquisition")
    require(
        entries[0][0]["plan"]["mode"] != "adaptive", "repeat a fixed witness plan for confirmation"
    )
    seen = set()
    for m, r in entries:
        waveforms = [fit["waveform_id"] for x in r["derived"]["readings"] for fit in x["fits"]]
        require(
            waveforms and not seen.intersection(waveforms), "duplicate raw frame across lab records"
        )
        seen.update(waveforms)
    labs = {}
    for m, r in entries:
        p = m["profile"]
        labs.setdefault(p["lab"], {})[p["role"]] = (p, r["derived"])
    require(
        len(labs) == 2 and all(set(v) == {"dut", "control"} for v in labs.values()),
        "one pair per lab",
    )
    pairs = list(labs.values())
    for lab in pairs:
        p, run = lab["dut"]
        q, control = lab["control"]
        require(
            all(
                p[k] == q[k]
                for k in (
                    "operator",
                    "asset",
                    "fixture",
                    "calibration",
                    "board",
                    "board_id",
                    "idn",
                    "firmware",
                    "host",
                    "ratio_re",
                    "ratio_im",
                    "systematic",
                )
            ),
            "unmatched control",
        )
        require(
            p["dut"] != q["dut"] and run["outcome"] == "witness" and control["outcome"] == "pass",
            "missing positive or negative control",
        )
    a, b = [lab["dut"][0] for lab in pairs]
    require(
        a["dut"] == b["dut"]
        and all(a[k] != b[k] for k in ("operator", "asset", "calibration", "fixture")),
        "independent setups on the same device required",
    )

    require(
        pairs[0]["control"][0]["dut"] != pairs[1]["control"][0]["dut"],
        "distinct control devices required",
    )
    spec, _ = verify_plan(entries[0][0]["plan"])

    def failed(x):
        values = {}
        for v in x["dut"][1]["readings"]:
            if v["verdict"] != "fail":
                continue
            t = Tone(**v["tone"])
            band = spec.band(t.hz)
            low, high = max(0, v["gain"] - v["guard"]), v["gain"] + v["guard"]
            side = "low" if high < band.minimum else "high" if low > band.maximum else None
            require(side is not None, "failure interval overlaps specification")
            values[t] = (side, low, high)
        return values

    first, second = map(failed, pairs)
    common = first.keys() & second.keys()
    require(common, "different failures")
    agreement = []
    for t in sorted(common):
        side, low, high = first[t]
        other, start, end = second[t]
        require(side == other, "opposite failure directions")
        require(max(low, start) <= min(high, end), "replicate gain intervals do not overlap")
        agreement.append(
            dict(
                tone=t.to_dict(),
                direction=side,
                common_gain_interval=[max(low, start), min(high, end)],
            )
        )
    return {
        "level": "paired instrument reports, provenance self-attested",
        "dut": a["dut"],
        "plan": entries[0][0]["plan"]["id"],
        "witnesses": [t.to_dict() for t in sorted(common)],
        "agreement": agreement,
        "receipts": sorted(digest(r) for m, r in entries),
    }
