"""Read only the voltage and current arrays of the pinned DTU measurements.

This is a bounded reader for five particular uncompressed float64 ASDF
members. No constructors or source expressions in the files are run.
"""

from __future__ import annotations

import math
import re
import struct
import urllib.request
import zlib
from pathlib import Path

from nullbench.model import require

ARCHIVE = "https://github.com/dtu-act/loudspeaker-measurements-data/releases/download/v1.0/loudspeaker-measurements.zip"
SIZE = 959639251
# Location of each local header, compressed size, expanded length and ZIP CRC.
MEMBERS = {
    "purifi": (69, 38410081, 55309176, 1730065065),
    "bo-encl": (38671883, 129521599, 190820333, 2728106611),
    "huawei-resonator-1": (168479386, 267025497, 381172913, 849187783),
    "huawei-vented-1": (435769096, 261694370, 380951324, 3597818105),
    "libratone_3inch": (697776256, 261815807, 381765618, 1705730365),
}


def source(name, archive=None, download=False):
    """Accept the original local archive, the named extracted file or an explicit range request."""
    require(
        name in MEMBERS and download == (archive is None),
        "select a local input or request a download",
    )
    first, size, length, crc = MEMBERS[name]
    if download:
        # Read one public compressed member. Never use a full response as a slice.
        end = first + size + 30 + len(name + "/processed.asdf") + 32 - 1
        r = urllib.request.Request(ARCHIVE, headers={"Range": f"bytes={first}-{end}"})
        with urllib.request.urlopen(r, timeout=180) as reply:
            require(
                reply.status == 206
                and reply.headers["Content-Range"] == f"bytes {first}-{end}/{SIZE}",
                "server did not return the requested data range",
            )
            block = reply.read(end - first + 2)
        require(len(block) == end - first + 1, "short source object")
    else:
        path = Path(archive)
        if path.is_dir():
            path = path / name / "processed.asdf"
        require(path.is_file() and not path.is_symlink(), "missing measurement file")
        if path.suffix == ".asdf":
            require(path.stat().st_size == length, "unexpected measurement size")
            body = path.read_bytes()
            require(zlib.crc32(body) == crc, "wrong archive member")
            return body
        require(path.stat().st_size == SIZE, "supply the DTU v1.0 archive or a processed.asdf file")
        with path.open("rb") as f:
            f.seek(first)
            block = f.read(size + 512)
    return unpack(name, block)


def unpack(name, block):
    _, size, length, crc = MEMBERS[name]
    require(len(block) >= 30 and block[:4] == b"PK\x03\x04", "missing ZIP header")
    n, ext = struct.unpack_from("<HH", block, 26)
    require(
        block[30 : 30 + n] == (name + "/processed.asdf").encode()
        and ext <= 256
        and block[8:10] == b"\x08\x00",
        "wrong ZIP member",
    )
    start = 30 + n + ext
    decoder = zlib.decompressobj(-15)
    body = decoder.decompress(block[start : start + size], length + 1)
    require(
        decoder.eof
        and not decoder.unused_data
        and not decoder.unconsumed_tail
        and len(body) == length
        and zlib.crc32(body) == crc,
        "wrong driver data",
    )
    return body


def directory(body):
    """Only read numerical measurements from a fixed archive layout."""
    import numpy as np

    pos = body.find(b"\xd3BLK", 0, 2_000_000)
    require(pos > 0 and body.startswith(b"#ASDF "), "unsupported measurement container")
    header = body[:pos].decode("utf-8")
    blocks = []
    while body[pos : pos + 4] == b"\xd3BLK":
        require(pos + 54 <= len(body), "truncated array header")
        size, flags, compression, allocated, used, ndata = struct.unpack_from(
            ">HI4sQQQ", body, pos + 4
        )
        require(
            size == 48
            and not flags
            and compression == bytes(4)
            and used == ndata == allocated
            and pos + 54 + ndata <= len(body),
            "unsupported array storage",
        )
        pos += 54
        blocks.append((pos, ndata))
        pos += allocated
    entries = {}
    for row in header.split("\n- amp_ratio: ")[1:]:

        def field(key, row=row):
            found = re.findall(r"^\s*" + key + r": (.*)$", row, re.M)
            require(len(found) == 1, "missing or ambiguous field " + key)
            return found[0]

        label = field("measurement_name")
        if not label.startswith(("pinknoise_5s_", "sweep_5s_")):
            continue
        amp = row.splitlines()[0]
        kind = "sweep" if label.startswith("sweep_") else "seed" + field("seed")
        band = field("bandwidth_fname")
        require(
            kind in {"sweep", "seed0", "seed1"}
            and re.fullmatch(r"1-(?:1|2|4|8|16|32)", amp)
            and re.fullmatch(r"[a-zA-Z0-9.-]{1,30}", band),
            "unexpected measurement id",
        )
        match = re.search(
            r"\n  input_data: !core/ndarray-\S+\n    source: (\d+)\n    datatype: float64\n    byteorder: little\n    shape: \[(\d+), 4\]",
            row,
        )
        require(
            match
            and field("input_names") == "[voltage, current, displacement, velocity]"
            and field("input_units") == "[V, A, mm, m/s]",
            "unexpected channel layout",
        )
        i, n = map(int, match.groups())
        require(
            i < len(blocks) and 1000 <= n <= 500000 and blocks[i][1] == n * 32,
            "incorrect voltage/current length",
        )
        x = np.frombuffer(body, "<f8", n * 4, blocks[i][0]).reshape(-1, 4)[:, :2]
        fs = int(field("samplerate"))
        key = (band, amp, kind)
        require(fs == 8000 and key not in entries, "unexpected sampling or repeated measurement")
        entries[key] = dict(
            fs=fs,
            low=float(field("bandwidth_flow")),
            high=float(field("bandwidth_fhigh")),
            nominal=float(field("resonance_frequency")),
            x=x,
            source=i,
            repetitions=int(field("num_reps")),
            volts=float(field("vrms")),
        )
    require(
        entries and len(entries) == len({e["source"] for e in entries.values()}),
        "empty or reused input arrays",
    )
    return entries


class Meter:
    """Estimate complex impedance only at requested frequencies. No time records leave this object."""

    def __init__(self, row):
        import numpy as np

        self.fs = row["fs"]
        x = row["x"]
        require(np.isfinite(x).all(), "nonfinite input")
        self.size = len(x)
        self.data = np.hanning(len(x))[:, None] * (x - x.mean(axis=0))
        self.spectra = np.fft.rfft(self.data, axis=0)
        self.checked = set()

    def measure(self, h, direct=False):
        import numpy as np

        require(type(h) is int and 20 <= h <= 640, "request outside the audit grid")
        k = round(h * self.size / self.fs)
        require(k > 3 and k + 3 < len(self.spectra), "not enough bins")
        V, I = self.spectra[k - 3 : k + 4].T

        def estimate(a, b):
            ii = np.vdot(b, b).real
            vv = np.vdot(a, a).real
            require(min(ii, vv) > 0, "unexcited interval")
            v = np.vdot(b, a)
            z = v / ii
            return [float(z.real), float(z.imag), float(abs(v) ** 2 / (ii * vv))]

        obs = estimate(V, I)
        require(all(map(math.isfinite, obs)), "invalid estimate")
        if direct:
            t = np.arange(self.size) / self.size
            wave = np.exp((-2j * math.pi) * np.arange(k - 3, k + 4)[:, None] * t[None, :])
            a, b = (wave @ self.data).T
            other = estimate(a, b)
            require(np.allclose(other, obs, rtol=1e-8, atol=1e-8), "direct sum disagrees with FFT")
            self.checked.add(h)
        return [round(a, 6) for a in obs]
