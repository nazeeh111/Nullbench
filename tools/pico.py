"""Replay or acquire the archive-derived ADC screen on a dedicated test jig.

Uses the unmodified serial protocol described in docs/BENCH.md. Hardware
mode requires an explicit serial port and a matching physical board ID.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import time
from pathlib import Path

from nullbench.adc import CONTROL, HOLD, TRAIN, acquire_pair, check_policy
from nullbench.model import canonical, digest, read, require, save


class Archived:
    def __init__(self, name):
        require(name in TRAIN + HOLD + CONTROL, "unknown archive unit")
        self.rows = read("bench/archives/adc/witness-rows.json")[name]
        self.serial = "archive" + name
        self.duty = None

    def exchange(self, command):
        if command == "n":
            return self.serial
        if command.startswith("p "):
            self.duty = int(command.split()[1])
            return f"Set PWM duty:{self.duty:5d}"
        require(command == "a 12", "unexpected command")
        return ",".join(str(x) for x in self.rows[str(self.duty)])


def serial_intent(port, serial_number, policy):
    require(
        re.fullmatch(r"(/dev/(cu\.usbmodem[A-Za-z0-9_-]+|ttyACM\d+)|COM[1-9][0-9]*)", port),
        "name an individual USB serial device",
    )
    require(re.fullmatch(r"[A-Fa-f0-9]{16}", serial_number), "expected Pico serial number in hex")
    check_policy(policy)
    return {
        "format": "nullbench-pico-serial/1",
        "port": port,
        "board": serial_number,
        "test": policy,
    }


def serial_arm(port, serial_number, policy):
    return "JIG-" + digest(serial_intent(port, serial_number, policy))[:16]


def serial_readback(dest):
    folder = Path(dest)
    require(not folder.is_symlink() and folder.is_dir(), "invalid capture path")
    for file in ["intent.json", "receipt.json"]:
        path = folder / file
        require(
            not path.is_symlink() and path.is_file() and path.stat().st_size < 65536,
            "incomplete or invalid Pico record",
        )
    marker = read(folder / "intent.json")
    require(
        marker == serial_intent(marker["port"], marker["board"], marker["test"]),
        "invalid Pico intent",
    )
    record = read(folder / "receipt.json")
    saved = record["payload"]
    require(
        record["id"] == digest(saved)
        and saved["intent"] == digest(marker)
        and saved["source"] == "serial, operator-identified",
        "invalid serial receipt",
    )
    traffic = iter(saved["traffic"])

    def replay(command):
        item = next(traffic, None)
        require(
            isinstance(item, list)
            and len(item) == 2
            and item[0] == command
            and isinstance(item[1], str),
            "Pico traffic changed",
        )
        return item[1]

    recomputed = acquire_pair(replay, lambda delay: None, marker["test"], marker["board"])
    require(
        next(traffic, None) is None and digest(recomputed) == digest(saved["result"]),
        "Pico samples disagree with saved verdict",
    )
    return record


def live(port, serial_number, policy, arm, dest):
    intent = serial_intent(port, serial_number, policy)
    dest = Path(dest)
    if dest.exists():
        require(
            (dest / "receipt.json").is_file(),
            "earlier capture interrupted, inspect board before any new run",
        )
        require(read(dest / "intent.json") == intent, "capture ID reused")
        return serial_readback(dest)
    require(arm == serial_arm(port, serial_number, policy), "confirm dedicated PWM jig")
    import serial

    dest.mkdir(parents=True, exist_ok=False)
    save(dest / "intent.json", intent)
    require(read(dest / "intent.json") == intent, "Pico intent readback failed")
    traffic = []
    with serial.Serial(port=port, baudrate=115200, timeout=2, write_timeout=2) as dev:

        def exchange(command):
            request = (command + "\n").encode("ascii")
            require(dev.write(request) == len(request), "short serial command")
            packet = dev.read_until(b"\n", 128)
            require(packet.endswith(b"\n"), "incomplete reply")
            response = packet.decode("ascii").strip()
            traffic.append([command, response])
            return response

        result = acquire_pair(exchange, time.sleep, policy, serial_number)
    data = {
        "source": "serial, operator-identified",
        "result": result,
        "traffic": traffic,
        "intent": digest(intent),
        "captured_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    save(dest / "receipt.json", dict(id=digest(data), payload=data))
    return serial_readback(dest)


def regrade_board(trace, policy):
    """Rebuild the sequence from the supplied raw samples in host code."""
    require(
        isinstance(trace, dict)
        and set(trace) == {"format", "board", "carrier_hz", "source", "legacy", "added", "rows"}
        and trace["format"] == "nullbench-pico/1",
        "not a supported board trace",
    )
    require(
        trace["source"] == "board-reported, provenance unverified", "unexpected claim of origin"
    )
    sn = trace["board"]
    require(isinstance(sn, str) and re.fullmatch(r"[0-9a-f]{16}", sn), "bad board identifier")
    require(
        type(trace["carrier_hz"]) is int and 1000 <= trace["carrier_hz"] <= 3000,
        "unreviewed carrier",
    )
    rows = trace["rows"]
    require(isinstance(rows, list) and len(rows) in (10, 12), "incomplete sequence")
    idx = 0
    level = None

    def replay(command):
        nonlocal idx, level
        if command == "n":
            return sn
        if command.startswith("p "):
            level = int(command[2:])
            return f"Set PWM duty:{level:5d}"
        require(command == "a 12" and idx < len(rows), "missing observation")
        row = rows[idx]
        require(
            isinstance(row, list) and len(row) == 2 and type(row[0]) is int and row[0] == level,
            "unexpected drive",
        )
        values = row[1]
        require(
            isinstance(values, list)
            and len(values) == 12
            and all(type(v) is int and 0 < v < 4095 for v in values)
            and max(values) - min(values) <= 24,
            "unstable samples",
        )
        idx += 1
        return ",".join(str(v) for v in values)

    result = acquire_pair(replay, lambda _: None, policy, sn)
    require(len(rows) == idx and level == 0, "replay incomplete")
    require(
        [r["decision"] for r in result["legacy"]] == trace["legacy"]
        and (result["added"] or {}).get("decision") == trace["added"],
        "board decisions do not match samples",
    )
    return {
        "source": trace["source"],
        "trace_id": digest(trace),
        "conversions": idx * 12,
        "board": sn,
        "legacy": result["legacy"],
        "added": result["added"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--policy", type=Path, default=Path("results/adc.json"))
    sub = p.add_subparsers(dest="mode", required=True)
    sub.add_parser("readback").add_argument("folder", type=Path)
    sub.add_parser("grade").add_argument("trace", type=Path)
    a = sub.add_parser("replay")
    a.add_argument("unit")
    for mode in ("prepare", "acquire"):
        q = sub.add_parser(mode)
        q.add_argument("port")
        q.add_argument("serial")
        if mode == "acquire":
            q.add_argument("--arm", required=True)
            q.add_argument("--out", required=True)
    args = p.parse_args()
    if args.mode == "readback":
        print(canonical(serial_readback(args.folder)))
        return
    obj = read(args.policy)
    rule = obj.get("policy", obj)
    if args.mode == "grade":
        print(canonical(regrade_board(read(args.trace), rule)))
    elif args.mode == "replay":
        jig = Archived(args.unit)
        result = acquire_pair(jig.exchange, lambda t: None, rule, jig.serial)
        print(canonical({"source": "archived ramp, no hardware", **result}))
    elif args.mode == "prepare":
        print(serial_arm(args.port, args.serial, rule))
    else:
        print(canonical(live(args.port, args.serial, rule, args.arm, args.out)))


if __name__ == "__main__":
    try:
        main()
    except (ImportError, OSError, ValueError, TypeError, KeyError, IndexError) as e:
        print(f"Pico run stopped. {e}", file=sys.stderr)
        raise SystemExit(2)
