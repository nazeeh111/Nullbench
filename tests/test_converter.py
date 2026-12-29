import hashlib
import unittest
from unittest.mock import patch

from tools.converter import check, ramp, read_source


class Converter(unittest.TestCase):
    def test_opt_in_only(self):
        with patch("urllib.request.urlopen") as fetch:
            with self.assertRaises(ValueError):
                check()
            with self.assertRaises(ValueError):
                check(raw="unrelated", download=True)
            with self.assertRaises(ValueError):
                read_source(None, "https://example.invalid/", True)
            fetch.assert_not_called()

    def test_reject_unmatched_truncated_and_reordered(self):
        raw = b"0," + b",".join([b"2000"] * 12) + b"\n"
        lock = dict(raw_sha256=hashlib.sha256(raw).hexdigest())
        with self.assertRaisesRegex(ValueError, "revision"):
            ramp(raw + b"\n", lock)
        with self.assertRaisesRegex(ValueError, "length"):
            ramp(raw, lock)
        altered = raw.replace(b"0,", b"1,", 1)
        with self.assertRaisesRegex(ValueError, "order"):
            ramp(altered, dict(raw_sha256=hashlib.sha256(altered).hexdigest()))
