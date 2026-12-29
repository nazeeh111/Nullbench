"""Generate the disjoint topology challenge from frozen seed and discrete BOMs."""

import random

from nullbench.forest import Response, atlas
from nullbench.model import Spec, save
from tools.development import SPECS, contract, space
from tools.freeze import verify


def cases(seed):
    rng = random.Random(seed)

    def pick(xs, k):
        return sorted(rng.sample(xs, k))

    yield space(
        contract(
            "duet",
            "Two independently damped traps",
            [("flat", 1000, 44000, 0.94, 1.04)],
            [1000, 5000, 39000, 44000],
        ),
        [
            ["R1", "in", "out", 22],
            ["R2", "out", "0", 18000],
            ["L1", "out", "a", 0.022],
            ["C1", "a", "b", 8.2e-9],
            ["R3", "b", "0", 4700],
            ["L2", "out", "c", 0.01],
            ["C2", "c", "d", 3.9e-9],
            ["R4", "d", "0", 4700],
        ],
        {
            "C1": pick([4.7e-9, 5.6e-9, 6.8e-9, 10e-9, 12e-9, 15e-9], 4),
            "C2": pick([2.7e-9, 3.3e-9, 4.7e-9, 5.6e-9, 6.8e-9], 3),
            "R3": pick([22, 33, 68, 100, 150, 220, 330, 470, 820], 5),
            "R4": pick([33, 68, 100, 150, 180, 270, 330, 390, 560], 5),
        },
        2,
    )
    yield space(
        contract(
            "tank",
            "Parallel resonator in a series feed",
            [("flat", 500, 48000, 0.90, 1.025)],
            [500, 2500, 40000, 48000],
        ),
        [
            ["R1", "in", "out", 47],
            ["L1", "in", "out", 1e-3],
            ["C1", "in", "out", 100e-9],
            ["R2", "out", "0", 1000],
        ],
        {
            "R1": pick([56, 82, 100, 120, 150, 220, 330, 470, 820, 1500, 2200, 3300], 8),
            "L1": pick([0.47e-3, 0.56e-3, 0.82e-3, 1.2e-3, 1.5e-3, 2.2e-3], 4),
            "C1": pick([47e-9, 68e-9, 82e-9, 120e-9, 150e-9, 220e-9], 4),
        },
        2,
    )
    yield space(
        contract(
            "window",
            "Loaded RC band-pass",
            [
                ("rumble", 100, 350, 0, 0.46),
                ("signal", 2000, 9000, 0.65, 1.06),
                ("image", 40000, 80000, 0, 0.45),
            ],
            [140, 4400, 78000],
        ),
        [
            ["C1", "in", "a", 220e-9],
            ["R1", "a", "0", 1000],
            ["R2", "a", "out", 2200],
            ["C2", "out", "0", 4.7e-9],
        ],
        {
            "R1": pick([390, 560, 680, 820, 1200, 1500, 1800], 4),
            "C1": pick([82e-9, 100e-9, 120e-9, 150e-9, 180e-9, 270e-9, 330e-9, 470e-9], 5),
            "C2": pick([1.8e-9, 2.2e-9, 3.3e-9, 5.6e-9, 6.8e-9, 8.2e-9, 10e-9], 5),
        },
        2,
    )
    yield space(
        contract(
            "twin",
            "Twin-T rejection network",
            [
                ("base", 100, 1300, 0.8, 1.02),
                ("reject", 9800, 10100, 0, 0.060),
                ("upper", 74000, 94000, 0.80, 1.02),
            ],
            [100, 9947, 93000],
        ),
        [
            ["R1", "in", "a", 1600],
            ["R2", "a", "out", 1600],
            ["C3", "a", "0", 20e-9],
            ["C1", "in", "b", 10e-9],
            ["C2", "b", "out", 10e-9],
            ["R3", "b", "0", 800],
        ],
        {
            "C3": pick([12e-9, 14e-9, 15e-9, 16e-9, 18e-9, 22e-9, 24e-9, 27e-9, 30e-9], 6),
            "R3": pick([470, 560, 620, 680, 750, 820, 910, 1000, 1200], 6),
            "R1": pick([1200, 1300, 1400, 1500, 1800, 2000, 2200], 4),
        },
        2,
    )
    yield space(
        contract(
            "ladder",
            "Terminated LC ladder",
            [("pass", 250, 14000, 0.5, 0.76), ("stop", 70000, 100000, 0, 0.25)],
            [250, 5000, 100000],
        ),
        [
            ["R1", "in", "a", 200],
            ["L1", "a", "b", 3.9e-3],
            ["C1", "b", "0", 10e-9],
            ["L2", "b", "out", 1e-3],
            ["C2", "out", "0", 3.3e-9],
            ["R2", "out", "0", 330],
        ],
        {
            "C1": pick([3.3e-9, 4.7e-9, 6.8e-9, 8.2e-9, 15e-9, 22e-9, 33e-9], 5),
            "L1": pick([1e-3, 1.5e-3, 2.2e-3, 3.3e-3, 4.7e-3, 5.6e-3, 6.8e-3], 4),
            "L2": pick([0.47e-3, 0.68e-3, 0.82e-3, 1.5e-3, 2.2e-3, 3.3e-3], 4),
        },
        2,
    )
    yield space(
        contract(
            "shelf",
            "Compensated divider with two taps",
            [("read", 1500, 85000, 0.14, 0.21)],
            [2200, 25000],
        ),
        [
            ["R1", "in", "a", 8200],
            ["R2", "a", "out", 1800],
            ["R3", "out", "0", 2200],
            ["C1", "in", "a", 330e-12],
            ["C2", "out", "0", 1e-9],
            ["C3", "a", "0", 56e-12],
        ],
        {
            "C1": pick([100e-12, 150e-12, 220e-12, 270e-12, 390e-12, 470e-12, 680e-12], 5),
            "C2": pick([330e-12, 470e-12, 680e-12, 820e-12, 1.2e-9, 1.5e-9, 2.2e-9], 4),
            "R2": pick([470, 1000, 1200, 1500, 2200, 2700, 3300], 4),
        },
        2,
    )
    yield space(
        contract(
            "match",
            "Loaded series matching section",
            [
                ("dc", 100, 1800, 0, 0.19),
                ("tone", 11000, 20000, 0.34, 0.6),
                ("spur", 70000, 100000, 0, 0.19),
            ],
            [1000, 15500, 100000],
        ),
        [
            ["R1", "in", "a", 390],
            ["C1", "a", "b", 22e-9],
            ["L1", "b", "out", 4.7e-3],
            ["R2", "out", "0", 330],
            ["R3", "out", "c", 1000],
            ["C2", "c", "0", 4.7e-9],
        ],
        {
            "C1": pick([12e-9, 15e-9, 18e-9, 27e-9, 33e-9, 39e-9, 47e-9], 5),
            "L1": pick([1.5e-3, 2.2e-3, 3.3e-3, 3.9e-3, 5.6e-3, 6.8e-3, 8.2e-3], 5),
            "R1": pick([180, 220, 270, 330, 470, 560], 4),
        },
        2,
    )


def validate(seed, write=False):
    ok = True
    for d in cases(seed):
        s = Spec.parse(d["spec"])
        ref = Response.from_net(d["reference"])
        proof = atlas(s, ref)
        passed = all(v == "pass" for rows in proof["ranges"].values() for _, _, v in rows)
        print(
            s.name,
            "OK" if passed else "INVALID",
            [(b.label, round(ref.gain(b.lo), 5), round(ref.gain(b.hi), 5)) for b in s.bands],
        )
        if not passed:
            print(proof["ranges"]["quick"])
        ok &= passed
    if not ok:
        raise ValueError("repair references before evaluation")
    if write:
        for d in cases(seed):
            save(SPECS / "heldout" / (d["spec"]["name"] + ".json"), d)


if __name__ == "__main__":
    validate(verify()["challenge_seed"], True)
