"""Audit destructive loss, information order and replay for the two-setting game."""

import contextlib
import io
import itertools
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nullbench.model import read
from tests.test_field_link import csv_bytes, rows
from tools import field_challenge as game
from tools.field_linear import Point, can_fit
from tools.field_source import encode


class Challenge(unittest.TestCase):
    def test_exact_with_overlap_and_negative_coordinates(self):
        rng = random.Random(4503)
        for _ in range(800):
            points = [Point(i, rng.randrange(-8, 9), rng.randrange(-9, 10)) for i in range(3)]
            u, r, e = [rng.randrange(4) for _ in range(3)]
            model = dict(u=u, reference=r, limit=e)
            for p in itertools.combinations(points, 2):
                self.assertEqual(game.independent(p, model), can_fit(p, u, e + r))
            self.assertEqual(game.independent(points, model), can_fit(points, u, e + r))

    def test_touching_and_one_tick_outside(self):
        a, b, c = [Point(i, x, y) for i, (x, y) in enumerate([(0, 0), (2, 6), (4, 8)])]
        cfg = dict(u=0, reference=0, limit=1)
        self.assertTrue(game.independent([a, b, c], cfg))
        self.assertFalse(game.independent([a, Point(1, 2, 7), c], cfg))
        self.assertFalse(game.independent([a, Point(1, 0, 3)], cfg))

    def test_policy_never_observes_repeat_and_cannot_mutate_case(self):
        order = []

        def read_capture(i):
            order.append(i)
            return csv_bytes(rows(100 * i))

        def reply(q):
            order.append("choose")
            self.assertEqual(q["original"], [0, 255])
            self.assertEqual(q["points"][0], [512000, 0])
            self.assertNotIn("source", q)
            act = game.choose(q, "maximin")
            q["model"]["u"] = 5000000
            q["points"].clear()
            return act

        trial = game.session("loop", read_capture, reply)
        self.assertEqual(order, [0, "choose", 1])
        self.assertEqual(trial["answer"]["outcome"], "decisive")
        self.assertEqual(trial["answer"]["repeat"], trial["answer"]["proposal"])
        self.assertEqual(trial["question"], game.digest(game.question("loop", rows())))

    def test_invalid_action_cannot_open_next_file(self):
        def first_only(k):
            self.assertEqual(k, 0)
            return csv_bytes(rows())

        for answer in (
            None,
            {"stop": 1},
            {"add": [4, 4]},
            {"add": [0, 4]},
            {"add": [3, 255]},
            {"add": [False, 4]},
            {"add": [1.0, 4]},
            {"add": [7, 3]},
            {"add": [4, 18], "note": "x"},
        ):
            with self.assertRaises(ValueError):
                game.session("loop", first_only, lambda _: answer)
        r = game.session("loop", first_only, lambda _: dict(stop=True))
        self.assertEqual(r["answer"]["outcome"], "abstain")
        self.assertEqual(len(r["source"]), 1)

    def test_cloned_measurements_rejected_even_if_reformatted(self):
        with self.assertRaisesRegex(ValueError, "same sweep"):
            game.session(
                "loop",
                lambda i: csv_bytes(rows()[::-1] if i else rows()),
                lambda _: dict(add=[2, 3]),
            )

    def test_consistent_line_and_flat_input_abstain(self):
        for slope in (15000, 0):
            q = game.question("loop", [Point(k, 3000 + k * slope, k * 1000) for k in range(256)])
            self.assertEqual(game.choose(q, "maximin"), {"stop": True})

    def test_distinct_matches_and_unsupported_pairs(self):
        pts = [Point(n, n * 10000, n * 1000) for n in range(10)]
        q = game.question("loop", pts)
        a = game.assignments(pts, [pts[0], pts[-1]], 3000)
        self.assertIsNone(a[5])
        self.assertIsNone(game.pick(a, 1, 2))
        self.assertIsNone(game.pick(a, 4, 6))
        self.assertEqual(game.score(None, q["model"])["status"], "unavailable")
        self.assertEqual(game.settle(q, pts, pts, {"add": [1, 4]})["outcome"], "unsupported")
        self.assertEqual(game.population(q, pts, a)["counts"], {"pairs": 28})

    def test_line_protocol_bounds(self):
        for raw in (
            b'{"add":[1,2],"add":[7,8]}\n',
            b'{"stop":true}',
            b" " * 1024 + b"\n",
            b'{"add":[NaN,9]}\n',
        ):
            source = io.TextIOWrapper(io.BytesIO(raw))
            with (
                patch("sys.stdin", source),
                contextlib.redirect_stdout(io.StringIO()),
                self.assertRaises(ValueError),
            ):
                game.request({"stage": "choose"})

    def test_local_receipt_is_recomputed(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            w = Path(tmp).resolve()
            p, r, dest = [w / k for k in ("a.csv", "b.csv", "out.json")]
            p.write_bytes(csv_bytes(rows()))
            r.write_bytes(csv_bytes(rows(1)))
            cmd = ["game", "--local", str(p), str(r)]

            def run(*args):
                with (
                    patch("sys.argv", cmd + [*args, str(dest)]),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    game.main()

            run("--out")
            run("--check")
            data = read(dest)
            self.assertFalse(data["armed"])
            self.assertNotIn(b"raw_mean", dest.read_bytes())
            data["reports"]["loop"]["answer"]["held"]["floor"] += 1
            dest.write_bytes(encode(data))
            with self.assertRaisesRegex(ValueError, "different policy trial"):
                run("--check")
            self.assertEqual(dest.read_bytes(), encode(data))
            with self.assertRaisesRegex(ValueError, "missing comparison grid"):
                run("--grid", "--check")

    def test_census_tracks_original_decisions(self):
        reports = game.audit()["reports"]
        self.assertEqual(sum(p["population"]["counts"]["pairs"] for p in reports.values()), 58009)
        for k, n, t in (("c3", 1106, 592), ("loop", 2326, 2194)):
            row = reports[k]["population"]["counts"]
            self.assertEqual((row["admissible"], row["repeat_decisive"]), (n, t))
