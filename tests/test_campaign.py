import unittest
from pathlib import Path

from nullbench.journal import inspect
from nullbench.model import read
from tools.campaign import campaign
from tools.resonators import evidence

from .test_core import DEMO, shortcase, tmp


class Campaign(unittest.TestCase):
    def test_end_to_end(self):
        d = shortcase()
        d["spec"]["title"] = "<em>Unsafe</em> </script>"
        with tmp() as folder:
            r = campaign(d, folder)
            p = Path(r["lab"])
            text = p.read_text()
            self.assertNotIn("<em>Unsafe</em>", text)
            self.assertIn("&lt;em&gt;Unsafe", text)
            self.assertEqual(r["newly_caught"], [DEMO])
            self.assertTrue((p.parent / "receipt.json").exists())
            self.assertEqual(read(p.parent / "decisions.json")[DEMO], "fail")
            head = r["head"]
            again = campaign(d, folder)
            self.assertEqual(head, again["head"])
            self.assertEqual(again["newly_caught"], [])
            self.assertEqual(again["added_this_run"], 0)
            p.write_text("conflict")
            with self.assertRaisesRegex(ValueError, "conflicting"):
                campaign(d, folder)
            self.assertEqual(p.read_text(), "conflict")
            self.assertEqual(inspect(Path(folder) / "history")["id"], head)

    def test_other_seed_bound(self):
        proof = evidence(17931)
        self.assertEqual(len(proof["informed_hits"]), 8)
        self.assertTrue(all(r["hits"] <= 8 for r in proof["policies"].values()))
        self.assertLess(max(v["outside_error_bound"] for v in proof["designs"].values()), 0.004)
