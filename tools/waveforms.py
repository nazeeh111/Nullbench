"""Run the complete two-channel SCPI state machine on reproducible synthetic buffers."""

import argparse
from pathlib import Path

from nullbench.emulator import Emulated, demonstration_profile
from nullbench.field import fixed_from_capture
from nullbench.model import digest, load_case, read, require, save
from nullbench.plan import compile_plan
from nullbench.rp import capture


def run(out):
    data = read("examples/ridge.json")
    name = read("examples/ridge-tolerances.json")["build"]
    _, ref, nets = load_case(data)
    synthetic = out / "waveforms"
    adaptive = compile_plan(data, adaptive=True)

    def execute(plan, role, tag, seed):
        profile = demonstration_profile(plan, role)
        profile["dut"] = "demo-" + (name if role == "dut" else "control")
        net = nets[name] if role == "dut" else ref
        profile["fixture"] = "demo-" + digest([net, seed])[:20]
        sim = Emulated(net, profile, seed=seed)
        result = capture(plan, profile, synthetic / tag, fixture=sim)
        require(
            result["derived"]["outcome"] == ("witness" if role == "dut" else "pass"),
            "synthetic demonstration changed",
        )
        print(tag, result["derived"]["outcome"], len(result["derived"]["readings"]), flush=True)

    execute(adaptive, "dut", "search", 11)
    fixed = fixed_from_capture(data, synthetic / "search", allow_synthetic=True)
    save(synthetic / "repeat.plan.json", fixed)
    execute(fixed, "dut", "repeat", 131)
    execute(fixed, "control", "control", 314)
    return fixed


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("results"))
    run(p.parse_args().out)
