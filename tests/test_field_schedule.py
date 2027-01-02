"""Independent bounded-run adversaries and price proofs."""

import itertools
import random
import unittest

from tools import field_schedule as s
from tools.field_intervention import cycle


class Schedule(unittest.TestCase):
    def test_sensitivity(self):
        self.assertTrue(s.audit())
        p = s.solve(18, 30)
        self.assertEqual([v["best_distance"] for v in p["cheaper"]][-2:], [2, 2])
        self.assertFalse(p["armed"])
        self.assertEqual(p["prior"]["distance"], 2)

    def test_price_witness_belongs_to_cheaper_menu(self):
        for bounds in ((19, 29), (48, 48), (12, 36), (1, 96), (1, 1)):
            plan = s.solve(*bounds)
            witness = plan["prior"]
            self.assertEqual(
                len(witness["offsets"]), len(plan["offsets"]) - 1 if plan["offsets"] else 12
            )
            self.assertEqual(witness["distance"], plan["cheaper"][-1]["best_distance"])
            self.assertLessEqual(witness["ambiguous"].count("1"), 1)

    def test_examples_are_admissible(self):
        rng = random.Random(31821)
        for _ in range(70):
            low = rng.randrange(1, 95)
            high = rng.randrange(low, 97)
            chosen = sorted(rng.sample(range(12), rng.randrange(1, 13)))
            witness = s.explain(low, high, chosen)
            live = witness["live"]
            self.assertEqual(len(live), 96)
            lengths = [len(list(g)) for _, g in itertools.groupby(live)]
            self.assertTrue(max(lengths) <= high and all(k >= low for k in lengths[1:-1]))
            selected = "".join(live[8 * j : 8 * j + 8] for j in chosen if j != witness["lost"])
            self.assertEqual(selected.count("1"), witness["distance"])
            if witness["distance"] < 3:
                a = witness["ambiguous"]
                self.assertLessEqual(a.count("1"), 1)
                self.assertLessEqual(sum(x != y for x, y in zip(a, selected, strict=True)), 1)
            else:
                self.assertNotIn("ambiguous", witness)
            unable = any(s._below_three(low, high, set(chosen) - {j}) for j in chosen)
            self.assertEqual(unable, witness["distance"] < 3)

    def test_all_short_prefixes(self):
        for bounds in [(18, 30), (19, 29), (21, 27), (24, 24)]:
            weights = [
                [sum(bits[i : i + 8]) for i in range(0, 40, 8)] for bits in cycle(40, *bounds)
            ]
            for k in range(1, 6):
                for offsets in itertools.combinations(range(5), k):
                    expected = min(
                        sum(v[j] for j in offsets) - max(v[j] for j in offsets) for v in weights
                    )
                    self.assertEqual(s.explain(*bounds, offsets)["distance"], expected)

    def test_long_spacing_and_tamper(self):
        p = s.solve(48, 48)
        self.assertEqual(p["offsets"], [0, 1, 6, 7])
        self.assertTrue(s.verify(p))
        p["distance"] += 1
        with self.assertRaises(ValueError):
            s.verify(p)

    def test_global_five_lower_bound(self):
        # Every five arbitrary byte positions reduce to one of these 252
        # multisets of starting phases on the 48-sample periodic example.
        for positions in itertools.combinations_with_replacement(range(6), 5):
            seen = False
            for shift in range(48):
                zeros = [sum((shift + 8 * j + i) % 48 >= 30 for i in range(8)) for j in positions]
                if sum(zeros) - max(zeros) <= 2:
                    seen = True
                    break
            self.assertTrue(seen)

    def test_unresolved(self):
        p = s.solve(1, 96)
        self.assertIsNone(p["offsets"])
        self.assertEqual(p["status"], "unresolved")
        self.assertEqual(p["prior"]["distance"], 0)
        self.assertEqual(sum(r["normalized"] for r in p["cheaper"]), 2048)

    def test_input_validation(self):
        for lo, hi in [(0, 4), (True, 20), (3, 97), (5, 4), (1, 2.0)]:
            with self.assertRaises(ValueError):
                s.solve(lo, hi)
        for words in ([], [12], [0, 0], [2, 1], [False], [0, 6.0]):
            with self.assertRaises(ValueError):
                s.explain(19, 29, words)
