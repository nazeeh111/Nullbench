"""Produce the tolerance-aware specimen and a deployable comparison plan."""

import argparse
from pathlib import Path

from nullbench.model import Tone, load_case, read, save, spice
from nullbench.plan import compile_plan
from nullbench.robust import certify


def run(out):
    data = read("examples/ridge.json")
    r = certify(data, read("examples/ridge-tolerances.json"))
    t = Tone(r["universal"]["hz"], r["universal"]["recipe"])
    s, ref, nets = load_case(data)
    save(out / "tolerance.json", r)
    save(out / "plans" / "ridge-tolerance.plan.json", compile_plan(data, witness=t))
    for name, net in (
        ("nominal", nets[r["config"]["build"]]),
        ("corner", r["binding_corner"]),
        ("reference", ref),
    ):
        f = out / "plans" / ("ridge-" + name + ".cir")
        f.write_text(
            spice(net, [*s.legacy, t, Tone(t.hz + 1, t.recipe), Tone(r["nominal"]["hz"], t.recipe)])
        )
    print(r["universal"], r["premium_us"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("results"))
    run(parser.parse_args().out)
