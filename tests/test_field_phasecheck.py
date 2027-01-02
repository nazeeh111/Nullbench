"""Phase changes must survive control and clock sensitivity checks."""

from __future__ import annotations

import gzip
import unittest

from nullbench.model import canonical
from tools import field_phase as original
from tools import field_phasecheck as relative


def stream(at):
    """Alternating pulses at a movable origin, 682 or 683 cycles per block."""
    frame = (2**24 - 1) << at
    word = ((frame | (frame >> 48)) & (2**48 - 1)).to_bytes(6, "little")
    return (word * 683)[:4095]


def listed(values, others):
    """Check every integer correction directly. No breakpoint representation."""
    possibles = steps = 0
    for q in range(-24000, 24000):
        count = 0
        for a, b in others:
            if abs(relative.wrap(q + a)) <= 2000 and abs(relative.wrap(q + b)) <= 2000:
                count += 1
        if count >= 5:
            possibles += 1
            changed = [relative.wrap(v + q) for v in values]
            if max(changed) - min(changed) <= 3000:
                steps += all(d >= 8000 for d in changed) or all(d <= -8000 for d in changed)
    return possibles, steps


class RelativePhase(unittest.TestCase):
    def test_integer_intervals_and_inclusive_edges(self):
        zero = [[0, 0]] * 6
        examples = [
            ([10000] * 4, zero, "forced"),
            ([9999] * 4, zero, "ambiguous"),
            ([6000] * 4, zero, "ambiguous"),
            ([5999] * 4, zero, "excluded"),
            ([11999, 11000, 11000, 11843], [[-24000, -24000]] * 6, "forced"),
            ([23999, -23998, 23000, -23500], zero, "ambiguous"),
            ([15000] * 4, [[0, 0]] * 4 + [[5000, 5000]] * 2, "inconsistent"),
            ([-8000, -8000, -11000, -9000], [[0, 0]] * 5 + [[9000, 18000]], "ambiguous"),
        ]
        for motion, controls, name in examples:
            with self.subTest(motion=motion):
                actual = relative.identify(motion, controls)
                self.assertEqual(
                    (actual["admissible"], actual["support"]), listed(motion, controls)
                )
                self.assertEqual(actual["verdict"], name)

    def test_shared_origin_is_not_a_local_step(self):
        initial = {k: (300, 800) for k in relative.LANES}
        later = {k: (24300, 24800) for k in relative.LANES}
        result = relative.movement((0, initial), (24, later), 8)
        self.assertEqual(result["adjusted"], [0] * 4)
        self.assertEqual(result["steady"], 6)
        self.assertEqual(result["verdict"], "excluded")

    def test_missing_controls_are_never_stationary(self):
        a = {k: (0, 0) for k in (12, 13)}
        b = {k: (10000, 10000) for k in (12, 13)}
        r = relative.movement((0, a), (48, b), 8)
        self.assertTrue(r["conditional_step"])
        self.assertEqual(r["status"], "missing-controls")
        self.assertNotIn("verdict", r)
        with self.assertRaises(ValueError):
            relative.identify(r["motion"], [])

    def test_wrap_and_both_polarities(self):
        for origin in (0, 1, 7, 21, 24, 27, 46, 47):
            raw = stream(origin)
            phase = relative.independent(raw)
            self.assertEqual(phase, original.edges(raw))
            self.assertEqual(phase, (origin * 1000, (origin + 24) % 48 * 1000))
        with self.assertRaises(ValueError):
            relative.independent(bytes(4095))

    def test_shift_only_matched_channel_sets(self):
        data = dict(
            metadata=dict(
                trigger_cycle=100, trigger_sample_calibrated=False, reference_calibrated=False
            ),
            period_bins=24,
            channels=[
                dict(
                    logical=k,
                    channel=2 * (k - 8) + 1,
                    start_sample=344,
                    slot=7,
                    valid=True,
                    words=list(stream(2)),
                )
                for k in (12, 13)
            ],
        )

        def raw():
            return gzip.compress(canonical(data).encode())

        self.assertEqual(relative.sample(raw(), relative.PAIR)[0], 344)
        with self.assertRaises(ValueError):
            relative.sample(raw(), relative.LANES)
        data["channels"][0]["start_sample"] += 1
        with self.assertRaises(ValueError):
            relative.sample(raw(), relative.PAIR)

    def test_saved_amendment(self):
        t = relative.audit()
        self.assertEqual((t["full"], len(t["repeats"]), t["primary_unresolved"]), (400, 18, 6))
        self.assertEqual(t["focus"]["uncorrected"], "shared")
        self.assertEqual(t["focus"]["verdict"], "forced")
        self.assertEqual(t["focus"]["steady"], 6)
        self.assertTrue(all(r["status"] == "missing-controls" for r in t["repeats"]))

        self.assertEqual(t["census"], dict(excluded=398, ambiguous=1, forced=1))
        self.assertEqual(t["origin_outside"], 0)
        self.assertEqual(t["conditional_steps"], 0)
        self.assertEqual(max(abs(m) for x in t["repeats"] for m in x["adjusted"]), 1000)
        self.assertEqual(
            relative.digest(relative.read(relative.ROOT / "phase/verification.json")),
            "b0eb1f989e41b35a96939cb6b198bbd63ba0193ea1bb971cd6011c5b37de1276",
        )


def check_hardware(path):
    """Median of hardware rising-edge records, independently of the raw-bit reader."""
    import io
    from statistics import median

    from nullbench.model import decode, require
    from tools.field_timing import BUNDLE, Bench, members

    files = members(Bench("after", path).get(BUNDLE))

    def values(name):
        with gzip.GzipFile(fileobj=io.BytesIO(files[name])) as stream:
            b = stream.read(3_000_001)
        require(len(b) <= 3_000_000, "oversize packet")
        result = {}
        for lane in decode(b)["channels"]:
            origin = lane["start_sample"]
            phases = [
                (origin + 24 * i + r["first_phase_bin"]) % 48
                for i, r in enumerate(lane["phase_records"])
                if r["edge_count"] == 1
            ]
            require(len(phases) >= 650, "incomplete hardware edges")
            # Unwrap around the first rising edge. All these test packets are narrow.
            anchor = phases[0]
            local = [(h - anchor + 24) % 48 - 24 for h in phases]
            require(max(local) - min(local) <= 4, "dispersed hardware edges")
            result[lane["logical"]] = (anchor + median(local)) % 48
        return result

    def shifts(a, b):
        require(set(a) == set(b), "changed routing")
        return {k: (b[k] - a[k] + 24) % 48 - 24 for k in b}

    main = shifts(
        values("gate-scan101/ch08-001-00655.json.gz"), values("gate-scan101/ch08-002-01311.json.gz")
    )
    require(
        main == {k: {12: -12, 13: -13}.get(k, 0) for k in range(8, 16)}, "unexpected paired motion"
    )
    for run in range(3):
        trial = [
            values(f"phase8-check/r{run}-i{i}-code{n}.json.gz")
            for i, n in enumerate([0, 655, 1311, 1966, 1311, 655, 0])
        ]
        require(
            shifts(trial[1], trial[2]) == shifts(trial[5], trial[4]) == {12: 0, 13: -1},
            "unexpected repeat movement",
        )
    print(
        "Hardware rising-edge medians matched on both gates, six controls and three paired sweeps."
    )


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=check_hardware.__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--download", action="store_true")
    source.add_argument("--from-dir")
    check_hardware(p.parse_args().from_dir)
