"""Short exhaustive comparisons for shared, deletion-tolerant current masks."""

from __future__ import annotations

import itertools
import random
import unittest

from nullbench.model import read
from tools import field_charge, field_portfolio, field_results
from tools.field_source import ROOT, sha
from tools.field_sparse import Contract


class SharedPlans(unittest.TestCase):
    def test_every_one_loss_subset(self):
        rng = random.Random(219431)
        spec = Contract(1, 2)
        bound = field_portfolio.allowance(spec)
        for n in range(2, 9):
            for z in range(10):
                cases = [
                    field_portfolio.Budget(
                        "test",
                        r,
                        bound + rng.randrange(-2, 6) * 10000,
                        tuple(rng.randrange(5) * 10000 for _ in range(n)),
                        0,
                    )
                    for r in range(3)
                ]
                for drop in (0, 1):
                    proposed = field_portfolio.program(cases, spec, drop)
                    optimal = None
                    for k in range(n + 1):
                        for mask in itertools.combinations(range(1, n + 1), k):
                            all_cases = True
                            for case in cases:
                                checks = [
                                    case.base - sum(case.release[j - 1] for j in mask if j != lost)
                                    for lost in (mask if drop and mask else [None])
                                ]
                                if max(checks) > bound:
                                    all_cases = False
                                    break
                            if all_cases:
                                optimal = k
                                break
                        if optimal is not None:
                            break
                    if proposed["status"] == "impossible":
                        self.assertIsNone(optimal)
                    else:
                        self.assertTrue(proposed["lower"] <= optimal <= len(proposed["offsets"]))
                        field_portfolio.certify(spec, proposed["offsets"], cases, drop)

    def test_idle_envelope(self):
        mask = field_results.recipe(
            100, 2, dict(status="minimum", offsets=[1, 2, 3], dropped=1, interlock=True)
        )
        data = b"Time,Voltage_measured,Current_measured\n0,4.3,0\n10,4.2,0\n20,3.7,-2\n50,3.5,-2\n80,3.3,\n120,3.1,-2\n160,2.67,-2\n"
        attestation = dict(
            format="nullbench-idle/1", capture=sha(data), max_ua=70000, through_ms=10000
        )
        result = field_charge.evaluate(data, frozen=mask, idle_record=attestation)
        self.assertEqual(result["missing"], [4])
        self.assertEqual(result["idle_ms"], 10000)
        self.assertEqual(result["status"], "conditional-shortfall")
        for bad in (
            None,
            {**attestation, "max_ua": 70001},
            {**attestation, "through_ms": 9000},
            {**attestation, "capture": "wrong"},
        ):
            with self.assertRaises(ValueError):
                field_charge.evaluate(data, frozen=mask, idle_record=bad)
        ordinary = {**mask, "requires_idle_record": False}
        self.assertGreater(
            field_charge.evaluate(data, frozen=ordinary)["upper_uah"], result["upper_uah"]
        )
        with self.assertRaises(ValueError):
            field_charge.evaluate(data.replace(b"3.1,-2", b"3.1,"), frozen=ordinary)

    def test_shared_maximum_coverage(self):
        tables = field_results.menus()
        self.assertEqual(sum(g["recordings"] for g in tables), 759)
        self.assertEqual(sum(g["feasible"] for g in tables), 756)
        self.assertEqual(sum(t["complete"][3]["deletions"] for t in tables), 76354)
        self.assertEqual([g["complete"][3]["lower"] for g in tables], [104, 210, 0, 174, 103])
        self.assertEqual(len(tables[1]["partial"]["offsets"]), 240)

    def test_charge_criteria_and_repeat(self):
        r = read(ROOT / "cell/endpoint.json")
        self.assertEqual(r["summary"]["pair_blocks"], 6)
        self.assertEqual(r["summary"]["pair_cells"], 4)
        self.assertEqual(r["summary"]["pair_after_pass_cells"], 1)
        v = field_results.new_units()
        self.assertEqual((v["totals"]["confirmed"], v["totals"]["flag"]), (10, 14))
        self.assertEqual(sum(s["timer_only"] for s in v["cells"]), 10)
        self.assertEqual(sum(s["three_pass_readbacks"] for s in v["cells"]), 42)
        self.assertEqual(v["totals"]["endpoint"], 0)
