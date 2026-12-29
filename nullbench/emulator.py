"""Deterministic protocol test double. Generates sampled voltages, never verdicts."""

from __future__ import annotations

import math
import random
from cmath import phase

from .forest import Response, poly
from .model import require
from .plan import FS, N
from .rp import APPROVAL


def demonstration_profile(plan, role="dut"):
    return dict(
        lab="demo-lab",
        operator="demo-user",
        asset="demo-scope",
        dut="demo-" + role,
        role=role,
        host="127.0.0.1",
        idn="MOCK,RP-125,0,0",
        board="STEMlab 125-14 v1.0",
        board_id="1",
        firmware="2.07-651",
        fixture="demo-load",
        calibration="demo-through",
        valid_until="2099-01-01",
        ratio_re=1.0,
        ratio_im=0.0,
        systematic=0.002,
        approval=APPROVAL,
        plan=plan["id"],
    )


class Emulated:
    """Parse the instrument command set as state changes, then quantize two traces."""

    def __init__(self, net, profile, seed=11, fault=""):
        self.response = Response.from_net(net)
        self.rng = random.Random(seed)
        self.fault = fault
        self.profile = profile
        self.state = {
            "OUTPUT1:STATE": "OFF",
            "OUTPUT2:STATE": "OFF",
            "SYST:ERR:COUN": "0",
            "*IDN": profile["idn"],
            "SYST:BRD:NAME": profile["board"],
            "SYST:BRD:ID": profile["board_id"],
            "SYST:VERS": profile["firmware"],
        }
        if fault == "wrong_device":
            self.state["*IDN"] = "WRONG,SCOPE,99,0"
        if fault == "busy":
            self.state["OUTPUT2:STATE"] = "ON"
        self.closed = False
        self.events = []
        self.bursts = 0
        self.started = False
        self.driven = False
        self.data = None

    def pause(self, delay):
        require(delay >= 0, "bad timing")

    def close(self):
        self.closed = True

    def transact(self, c):
        require(not self.closed, "use after close")
        self.events.append(c)
        if c.endswith("?"):
            if c == "SOUR1:VOLT?" and self.fault == "wrong_voltage":
                return "0.4"
            if c == "ACQ:TRIG:FILL?" and self.fault == "timeout" and self.bursts:
                return "0"
            if c in ("ACQ:SOUR1:DATA?", "ACQ:SOUR2:DATA?"):
                require(self.data is not None and not self.started, "no stopped buffer")
                return self.data[0 if "1:" in c else 1]
            if c[:-1] not in self.state:
                raise ValueError(f"unimplemented readback {c}")
            return self.state[c[:-1]]
        if c in ("GEN:RST", "ACQ:RST"):
            require(self.state["OUTPUT1:STATE"] == "OFF", "reset while live")
            self.started = self.driven = False
        elif c == "SOUR1:TRIG:INT":
            require(
                self.state["OUTPUT1:STATE"] == "ON"
                and self.state["SOUR1:BURS:STAT"] == "BURST"
                and int(self.state["SOUR1:BURS:NOR"]) == 1,
                "expected one enabled burst",
            )
            self.bursts += 1
            self.driven = True
            if self.fault == "interrupt":
                raise KeyboardInterrupt()
        elif c == "ACQ:START":
            require(not self.started, "already acquiring")
            self.started = True
            self.state["ACQ:TRIG:FILL"] = "0"
        elif c == "ACQ:STOP":
            self.started = False
        elif c == "ACQ:TRIG NOW":
            require(self.started, "trigger before start")
            self.state["ACQ:TRIG:STAT"] = "TD"
            self.state["ACQ:TRIG:FILL"] = "1"
            if not (self.fault == "stale" and self.bursts >= 2):
                self.data = self._waveforms()
        else:
            key, value = c.split(" ", 1)
            self.state[key] = value
        return None

    def _waveforms(self):
        if not self.driven:
            q = "0.1" if self.fault == "hot" else "0"
            return ["{" + ",".join([q] * N) + "}"] * 2
        h = int(self.state["SOUR1:FREQ:FIX"])
        d = int(self.state["ACQ:DEC:Factor"])
        a = float(self.state["SOUR1:VOLT"])
        t = 1j * math.tau * h
        z = poly(self.response.numerator, t) / poly(self.response.denominator, t)
        start = self.rng.uniform(-math.pi, math.pi)
        w = math.tau * h * d / FS

        def wave(amp, p):
            return (
                "{"
                + ",".join(
                    f"{round((amp * math.cos(w * i + start + p) + self.rng.uniform(-0.00006, 0.00006)) * 8192) / 8192:.7f}"
                    for i in range(N)
                )
                + "}"
            )

        one = wave(a, 0)
        two = wave(a * abs(z), phase(z))
        if self.fault == "short":
            two = "{1,2,3}"
        if self.fault == "clip":
            one = one.replace("{", "{1,", 1).rsplit(",", 1)[0] + "}"
        if self.fault == "missing":
            one = "{" + ",".join(["0"] * N) + "}"
        return one, two
