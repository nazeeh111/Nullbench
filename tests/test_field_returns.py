"""Physical gate replay contracts, fresh synthetic streams and boundary failures."""

import csv
import io
import itertools
import random
import unittest

from nullbench.model import read
from tools import field_gate, field_return_audit
from tools import field_motion as motion
from tools import field_next as extra
from tools import field_recurrence as reference
from tools import field_response as live
from tools.field_intervention import cycle
from tools.field_readback import packet
from tools.field_source import ROOT
from tools.field_timing import rises


def inputs(change=-10, positions=motion.ORDER, change_class=False):
    f = io.StringIO()
    out = csv.writer(f, lineterminator="\n")
    out.writerow(["setting", *field_gate.COLUMNS])
    for t in (0, 1):
        signals = [reference.encode(18, 24)] * 6 + [
            bytes(6) if t and change_class else reference.encode(8 - 16 * t, 24),
            reference.encode((6 + change * t) % 48, 24),
        ]
        for j in positions:
            out.writerow([t, j, *[s[j] for s in signals]])
    return f.getvalue().encode()


class Returns(unittest.TestCase):
    def test_malformed_and_fast_alias(self):
        raw = packet({k: bytes([85] * 6) for k in range(8, 16)})
        invalid = field_gate.evaluate(raw)
        self.assertEqual(invalid["disposition"], "hold")
        self.assertEqual(len(invalid["incompatible"]), 8)
        for y in (
            raw[:-25],
            raw.replace(b"85", b"025"),
            raw.replace(b"85", b"256"),
            raw.replace(b"lane8", b"lane9"),
            raw.replace(b"85", b""),
            raw + b"4,,,,,,,,\n",
        ):
            with self.assertRaises(ValueError):
                field_gate.evaluate(y)

    def test_compatible_language(self):
        self.assertEqual(len(field_gate.legal()), 314)
        for bits in cycle(40, 19, 29):
            words = [sum(bits[8 * i + j] << j for j in range(8)) for i in field_gate.OFFSETS]
            for j in range(4):
                partial = words.copy()
                partial[j] = None
                partial[(j + 1) % 4] ^= 64
                self.assertTrue(field_gate.compatible(partial))

    def test_measured_controls(self):
        self.assertEqual(field_return_audit.audit(), 11)
        data = read(ROOT / "timing/native.json")
        self.assertEqual(data["packets"], 888)
        self.assertEqual(data["distinct_signals"], 857)
        self.assertEqual(data["intervention"]["changes_to_switching"], ["10", "12"])

    def test_packed_transitions(self):
        rng = random.Random(82)
        for _ in range(100):
            raw = bytes(rng.randrange(256) for _ in range(34))
            s = "".join(f"{v:08b}"[::-1] for v in raw)
            self.assertEqual(rises(raw), s.count("01"))

    def test_repeat_identity(self):
        low = packet({k: bytes(6) for k in range(8, 16)})
        with self.assertRaises(ValueError):
            field_gate.compare(low, low)
        valid = packet({k: reference.encode(9, 27) for k in range(8, 16)})
        self.assertFalse(field_gate.compare(low, valid)["consistent_with_recovery"])

    def test_setting_and_word_order(self):
        data = motion.parse(inputs())
        self.assertEqual(motion.analyze(data, 14)["pair"], [14, 15])
        for bad in (
            inputs()[:-24],
            inputs() + b"0,0,1,1,1,1,1,1,1,1\n",
            inputs().replace(b"lane10", b"X"),
            inputs().replace(b",0,", b",*,"),
        ):
            with self.assertRaises(ValueError):
                live.evaluate(bad, 14, [])
        with self.assertRaises(ValueError):
            live.evaluate(inputs(), 13, [])

    def test_refuse_useless_experiment(self):
        self.assertIsNone(live.evaluate(inputs(change_class=True), 14, [], True)["follow"])
        blocked = live.evaluate(inputs(-6), 14, [], True)
        self.assertEqual(blocked["action"], "hold")
        self.assertIn("exact target", blocked["reason"])
        self.assertIsNone(blocked["follow"])

    def test_control_and_flips_on_unseen_pulses(self):
        rng = random.Random(788)
        for _ in range(120):
            start = rng.randrange(48)
            width = rng.randrange(19, 30)
            measured = list(reference.encode(start, width))
            slot, err = rng.sample(range(6), 2)
            measured[slot] = None
            measured[err] ^= 1 << rng.randrange(8)
            state, possible = motion.explain(measured)
            self.assertEqual(state, "active")
            self.assertIn(start, possible)
            self.assertEqual(
                list(possible),
                sorted(
                    {
                        s
                        for (s, w), p in reference.MODEL.items()
                        if sum(
                            (a ^ b).bit_count()
                            for a, b in zip(measured, p, strict=True)
                            if a is not None
                        )
                        <= 1
                    }
                ),
            )

    def test_never_convert_a_bad_refinement_to_review(self):
        # Add one word that is impossible for any member of the pulse family.
        data = {
            (q, j): [reference.encode(4, 26)[j]] * 6 + [255, 0] for q in (0, 1) for j in range(6)
        }
        self.assertEqual(motion.analyze(data, 14)["steps"][0]["settled"], True)
        data[0, 5][0] = 85
        self.assertEqual(motion.analyze(data, 14)["action"], "hold")
        data[0, 4][3] = data[0, 3][3] = None
        with self.assertRaises(ValueError):
            motion.analyze(data, 14)

    def test_adversarial_clock_and_oracle(self):
        x = inputs()
        self.assertEqual(live.evaluate(x, 14, [])["action"], "hold")
        self.assertEqual(live.evaluate(x, 14, [], clock=2)["action"], "review")
        self.assertEqual(live.evaluate(x, 14, [], clock=3)["action"], "hold")
        q = live.evaluate(x, 14, [], periodic=True)
        self.assertEqual(q["decision"]["result"][1]["minimum"], 5)
        req = q["follow"]["next"]
        yes = dict(**req, value=reference.encode(6, 24)[req["offset"] % 6])
        a = live.evaluate(x, 14, [yes], True)
        self.assertEqual(a["action"], "review")
        self.assertEqual(a["decision"]["result"][1]["minimum"], 6)
        for trial in (
            [yes, yes],
            [dict(yes, value=256)],
            [dict(yes, value=True)],
            [dict(yes, offset=-1)],
        ):
            with self.assertRaises(ValueError):
                live.evaluate(x, 14, trial, True)
        with self.assertRaises(ValueError):
            live.evaluate(x, 14, [yes])
        self.assertEqual(live.evaluate(x, 14, [dict(yes, value=85)], True)["action"], "hold")

    def test_unseen_price_against_explicit_observation_overlap(self):
        # Enumerate entire sets of possible later observed bytes rather than
        # relying on the planner's pair-distance formula.
        for pulse in (reference.encode(6, 27), reference.encode(7, 22), reference.encode(47, 25)):
            plan = extra.compile_queries(list(pulse))
            models = reference.exact(pulse)

            def separated(js):
                for erasure in range(len(js) + 1):
                    books = {}
                    for (s, w), cost in models.items():
                        pred = bytes(
                            reference.MODEL[s, w][j % 6] for i, j in enumerate(js) if i != erasure
                        )
                        z = int.from_bytes(pred, "little")
                        for bit in range(-1, 0 if cost else len(pred) * 8):
                            y = z if bit < 0 else z ^ (1 << bit)
                            if books.setdefault(y, s) != s:
                                return False
                return True

            self.assertTrue(separated(plan["offsets"]))
            for n in range(plan["cost"]):
                self.assertFalse(
                    any(
                        separated(js) for js in itertools.combinations_with_replacement(range(6), n)
                    )
                )

    def test_different_rise_under_jitter(self):
        nominal = reference.encode(6, 27)
        for start in (5, 7):
            self.assertTrue(reference.shifted(nominal, (start, 33 - start), 1))
            self.assertFalse(reference.shifted(nominal, (start, 33 - start), 0))
