"""Small read-only parser for the pinned NASA and KAt level-5 numerical files.

No evaluation, object decoder, plug-in imports or filesystem extraction.
Callers verify content identity *before* using this reader.
"""

from __future__ import annotations

import math
import struct
import zlib
from array import array
from dataclasses import dataclass
from sys import byteorder

from nullbench.model import require

DTYPES = {1: "b", 2: "B", 3: "h", 4: "H", 5: "i", 6: "I", 7: "f", 9: "d", 12: "q", 13: "Q"}
MAX_RAW = 24 * 2**20
MAX_INFLATED = 128 * 2**20


@dataclass
class Record:
    name: str
    shape: tuple
    data: object
    imag: object = None

    def one(self):
        require(math.prod(self.shape) == 1, "expected one value")
        return self.data[0]

    def vector(self):
        require(
            len(self.shape) == 2
            and min(self.shape) == 1
            and self.imag is None
            and isinstance(self.data, array),
            "expected real vector",
        )
        return self.data


class Stream:
    def __init__(self, raw):
        self.raw = memoryview(raw)
        self.at = 0

    def done(self):
        return self.at == len(self.raw)

    def take(self, n):
        start = self.at
        self.at += n
        require(0 <= n and self.at <= len(self.raw), "truncated MATLAB block")
        return self.raw[start : self.at]

    def item(self, expected=None):
        tag, size = struct.unpack("<II", self.take(8))
        if tag >> 16:
            count = tag >> 16
            tag = tag & 65535
            require(1 <= count <= 4, "malformed short data element")
            value = self.raw[self.at - 4 : self.at - 4 + count]
        else:
            value = self.take(size)
            if tag != 15:
                self.take((-size) % 8)
        require(expected is None or tag == expected, "unexpected MATLAB data element")
        return tag, value

    def numbers(self, expected=None):
        tag, block = self.item(expected)
        require(tag in DTYPES, "non-numeric encoding")
        v = array(DTYPES[tag])
        v.frombytes(block)
        if byteorder != "little" and v.itemsize > 1:
            v.byteswap()
        return v

    def matrix(self, depth=0):
        require(depth <= 12, "excessive nesting")
        _, raw = self.item(14)
        if not raw:
            return Record("", (0, 0), [])
        s = Stream(raw)
        flags = s.numbers(6)
        require(len(flags) == 2 and not flags[0] & 0x600, "unsupported flags")
        code = flags[0] & 255
        imag = bool(flags[0] & 0x800)
        shape = tuple(s.numbers(5))
        require(2 <= len(shape) <= 5 and all(0 <= v <= 5000000 for v in shape), "bad dimensions")
        size = math.prod(shape)
        require(size <= 5000000, "matrix too large")
        name = bytes(s.item(1)[1]).decode("ascii")
        if code == 2:
            width = s.numbers(5)
            require(len(width) == 1 and 0 < width[0] <= 128 and not imag, "bad field width")
            w = width[0]
            block = bytes(s.item(1)[1])
            require(len(block) % w == 0 and len(block) // w <= 128, "bad MATLAB fields")
            keys = [
                block[i : i + w].split(b"\0")[0].decode("ascii") for i in range(0, len(block), w)
            ]
            require(
                len(set(keys)) == len(keys) > 0 and size * len(keys) <= 100000, "invalid schema"
            )
            data = [{k: s.matrix(depth + 1) for k in keys} for _ in range(size)]
        elif code == 1:
            require(size <= 100000 and not imag, "cell too large")
            data = [s.matrix(depth + 1) for _ in range(size)]
        elif code == 4:
            tag, value = s.item()
            require(tag in (1, 2, 4, 16, 17) and not imag, "unsupported string encoding")
            data = bytes(value).decode(
                {1: "latin1", 2: "latin1", 4: "utf-16le", 16: "utf-8", 17: "utf-16le"}[tag]
            )
            require(len(data) == size, "wrong string length")
        else:
            require(6 <= code <= 15, "unsupported MATLAB class")
            data = s.numbers()
            require(len(data) == size, "wrong element count")
        im = s.numbers() if imag else None
        require(s.done() and (im is None or len(im) == size), "extra data or short imaginary part")
        return Record(name, shape, data, im)


def parse(blob, expected):
    require(
        len(blob) <= MAX_RAW
        and blob.startswith(b"MATLAB 5.0 MAT-file")
        and blob[124:128] == b"\x00\x01IM",
        "expected the archived level-5 format",
    )
    s = Stream(blob[128:])
    if bytes(s.raw[:4]) == b"\x0f\0\0\0":
        _, compressed = s.item(15)
        require(s.done(), "expected one compressed block")
        dec = zlib.decompressobj()
        expanded = dec.decompress(compressed, MAX_INFLATED + 1)
        require(
            dec.eof and not dec.unused_data and len(expanded) <= MAX_INFLATED,
            "invalid or oversized compressed block",
        )
        s = Stream(expanded)
    result = s.matrix()
    require(s.done() and result.name == expected, "unexpected object name or trailing bytes")
    return result.one()
