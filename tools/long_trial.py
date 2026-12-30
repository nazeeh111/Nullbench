"""Prespecified transfer of impedance peaks across previously unused longer records."""

from __future__ import annotations

import argparse
import hashlib
import math
import re
import struct
from collections import Counter
from pathlib import Path

from nullbench.model import canonical, digest, read, require
from tools.driver_data import MEMBERS, Meter, source
from tools.driver_policy import grade, screen, settings
from tools.driver_trial import write
from tools.resonance import suggest
from tools.resonance_trial import METHODS, cost, original_data
from tools.resonance_trial import lock as earlier

ROOT = Path("output/trace/long")
LOCK = Path("bench/long-checked-lock.json")
NAMES = list(MEMBERS)[1:]


def fingerprint():
    paths = ["docs/LONG-PROTOCOL.md", "tools/long_trial.py"]
    return dict(
        format="nullbench-long-protocol/1",
        earlier=earlier(),
        files={f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in paths},
    )


def lock():
    value = read(LOCK)
    require(value == fingerprint(), "long recording protocol changed")
    return digest(value)


def arrays(raw):
    """Index only the two long noise channels in the known, hashed member."""
    import numpy as np

    p = raw.index(b"\xd3BLK", 0, 2_000_000)
    header = raw[:p].decode()
    offsets = []
    while raw[p : p + 4] == b"\xd3BLK":
        hdr, flags, compression, space, size, n = struct.unpack_from(">HI4sQQQ", raw, p + 4)
        require(
            hdr == 48
            and not flags
            and compression == bytes(4)
            and n == size == space
            and p + 54 + n <= len(raw),
            "unknown storage",
        )
        offsets.append((p + 54, n))
        p += 54 + n
    result = {}
    seen = set()
    for chunk in header.split("\n- amp_ratio: ")[1:]:

        def get(key, chunk=chunk):
            matches = re.findall(r"^\s*" + key + r": (.*)$", chunk, re.M)
            require(len(matches) == 1, "missing or repeated signal metadata")
            return matches[0]

        label = get("measurement_name")
        if not label.startswith("pinknoise_60s_"):
            continue
        band = get("bandwidth_fname")
        key = band + "_" + chunk.splitlines()[0]
        seed = int(get("seed")) - 123456789
        require(
            seed in (0, 1)
            and key.endswith("_1-1")
            and label.startswith(f"pinknoise_60s_seed_{seed}_amp_1-1_")
            and (key, seed) not in result
            and get("input_names") == "[voltage, current, displacement, velocity]"
            and get("input_units") == "[V, A, mm, m/s]"
            and int(get("samplerate")) == 8000,
            "unknown long recording",
        )
        m = re.search(
            r"\n  input_data: !core/ndarray-\S+\n    source: (\d+)\n    datatype: float64\n    byteorder: little\n    shape: \[(\d+), 4\]",
            chunk,
        )
        require(m is not None, "incorrect long channel storage")
        i, n = map(int, m.groups())
        require(
            n == 479995 and i < len(offsets) and i not in seen and offsets[i][1] == n * 32,
            "invalid long record",
        )
        seen.add(i)
        raw_view = np.frombuffer(raw, "<f8", n * 4, offsets[i][0]).reshape(n, 4)
        result[key, seed] = dict(
            fs=8000,
            x=raw_view[:, :2],
            low=float(get("bandwidth_flow")),
            high=float(get("bandwidth_fhigh")),
        )
    require(
        result and set(result) == {(key, i) for key, _ in result for i in (0, 1)}, "missing pair"
    )
    return result


class Pooled:
    """Independent non-overlapping segments. Estimate the ratio after summing powers."""

    def __init__(self, row):
        import numpy as np

        self.fs = row["fs"]
        m = len(row["x"]) // 12
        self.size = m
        data = row["x"][: m * 12].reshape(12, m, 2)
        y = np.hanning(m)[None, :, None] * (data - data.mean(axis=1, keepdims=True))
        self.v = np.fft.rfft(y, axis=1)

    def measure(self, h):
        import numpy as np

        k = round(h * self.size / self.fs)
        x = self.v[:, k - 3 : k + 4]
        a, b = x[:, :, 0], x[:, :, 1]
        vv = float(np.sum(abs(a) ** 2))
        ii = float(np.sum(abs(b) ** 2))
        require(min(ii, vv) > 0, "empty spectral window")
        cross = np.sum(a * b.conjugate())
        z = cross / ii
        return [round(float(v), 6) for v in (z.real, z.imag, abs(cross) ** 2 / (vv * ii))]


def winner(observed):
    good = [h for h, (_, _, q) in observed.items() if q >= 0.95]
    return max(good, key=lambda h: (power(observed[h]), h), default=None)


def power(row):
    return sum(round(v * 1e6) ** 2 for v in row[:2])


def propose(original, rows):
    groups = {}
    for key, seed in sorted(rows):
        if seed:
            continue
        initial = original["proposals"][key]["action"]
        old = initial["sites"]
        scale = initial["scale"]
        row = rows[key, 0]
        require(settings(row["low"], row["high"]) == old, "different signal band")
        meter = Meter(row)
        values = {h: meter.measure(h, True) for h in old}
        tracks = {}
        for method in METHODS:
            seen = {h: values[h] for h in old}
            walk = []
            for _ in range(8):
                h = suggest(old, seen, scale, method)
                require(type(h) is int and h not in seen and old[0] < h < old[-1], "wrong purchase")
                if h not in values:
                    values[h] = meter.measure(h, True)
                walk.append(h)
                seen[h] = values[h]
            tracks[method] = walk
        require(meter.checked == set(values), "incomplete direct sums")
        groups[key] = dict(
            old=old, scale=scale, primary={str(k): v for k, v in values.items()}, paths=tracks
        )
    return dict(
        format="nullbench-long-choices/1", protocol=lock(), member=original["member"], groups=groups
    )


def evaluate(saved, rows):
    groups = {}
    for key, trial in saved["groups"].items():
        old = trial["old"]
        table = {}
        for method, meter in [
            ("primary", Meter(rows[key, 0])),
            ("repeat", Meter(rows[key, 1])),
            ("pooled", Pooled(rows[key, 1])),
        ]:
            candidates = {h: meter.measure(h) for h in range(old[0], old[-1] + 1)}
            peak = winner(candidates)
            require(peak is not None, "no usable point in grid")
            selected = {h: candidates[int(h)] for h in trial["primary"]}
            if method != "pooled":
                for h in sorted({*map(int, selected), peak}):
                    require(candidates[h] == meter.measure(h, True), "direct check failed")
            if method == "primary":
                require(selected == trial["primary"], "changed original estimates")
            table[method] = dict(
                peak_hz=peak,
                peak=candidates[peak],
                grid=dict(Counter(grade(x, trial["scale"]) for x in candidates.values())),
                **({} if method == "primary" else dict(selected=selected)),
            )
        groups[key] = table
    return dict(format="nullbench-long-replay/1", choices=digest(saved), records=groups)


def summarize(records, full=False):
    counts = Counter()
    hits = {k: {x: [0] * 9 for x in ("primary", "repeat", "pooled")} for k in METHODS}
    stats = {k: Counter() for k in METHODS}
    for name, (original, choices, exam) in records.items():
        require(
            original["driver"] == name
            and choices["member"] == original["member"]
            and exam["choices"] == digest(choices)
            and choices["protocol"] == lock()
            and set(choices["groups"])
            == set(exam["records"])
            == {k for k in original["proposals"] if k.endswith("_1-1")},
            "wrong trial or missing group",
        )
        for key, c in choices["groups"].items():
            counts["groups"] += 1
            action = original["proposals"][key]["action"]
            old = c["old"]
            scale = c["scale"]
            trial = exam["records"][key]
            require(
                action["sites"] == old
                and action["scale"] == scale
                and set(c["paths"]) == set(METHODS),
                "changed starting points",
            )
            union = {str(h) for q in [old, *c["paths"].values()] for h in q}
            values = {}
            for kind in ("primary", "repeat", "pooled"):
                row = trial[kind]
                data = c["primary"] if kind == "primary" else row["selected"]
                require(
                    set(data) == union
                    and sum(row["grid"].values()) == old[-1] - old[0] + 1
                    and old[0] <= row["peak_hz"] <= old[-1]
                    and row["peak"][2] >= 0.95,
                    "incomplete long grid",
                )
                for v in data.values():
                    require(
                        len(v) == 3
                        and all(math.isfinite(x) for x in v)
                        and 0 <= v[2] <= 1
                        and (v[2] < 0.95 or power(v) <= power(row["peak"])),
                        "invalid selected estimate",
                    )
                values[kind] = data
                before = screen([data[str(h)] for h in old], scale)
                counts[kind + "_" + before] += 1
                if before == "pass":
                    counts[kind + "_missed_existing"] += int(bool(row["grid"].get("fail")))
            eligible = screen([c["primary"][str(h)] for h in old], scale) == "pass"
            for policy, walk in c["paths"].items():
                known = {h: c["primary"][str(h)] for h in old}
                require(len(walk) == 8, "incomplete probe budget")
                for turn, h in enumerate([None, *walk]):
                    if turn:
                        require(
                            type(h) is int and h not in known and old[0] < h < old[-1],
                            "invalid measurement",
                        )
                        if full:
                            require(
                                h == suggest(old, known, scale, policy),
                                "proposal differs from prefix",
                            )
                        known[h] = c["primary"][str(h)]
                        stats[policy]["purchases"] += 1
                        stats[policy]["cost_us"] += cost(h)
                    chosen = winner(known)
                    if chosen is not None:
                        for kind, readings in values.items():
                            x = readings[str(chosen)]
                            hits[policy][kind][turn] += int(
                                x[2] >= 0.95
                                and power(x) * 10000 >= power(trial[kind]["peak"]) * 95**2
                            )
                first = next((h for h in walk if grade(known[h], scale) == "fail"), None)
                if eligible and first:
                    stats[policy]["hit"] += 1
                    again = values["repeat"]
                    stats[policy]["confirmed"] += int(
                        screen([again[str(h)] for h in old], scale) == "pass"
                        and grade(again[str(first)], scale) == "fail"
                    )
    return dict(counts=dict(counts), near_peak=hits, methods={k: dict(v) for k, v in stats.items()})


def run(name, root, path, download, stage):
    original, _ = original_data(name)
    raw = source(name, path, download)
    require(hashlib.sha256(raw).hexdigest() == original["member"], "wrong data")
    measured = arrays(raw)
    proposed = propose(original, measured)
    saved = root / name / "search.json"
    write(saved, proposed)
    print(name, "sealed", digest(proposed), flush=True)
    if not stage:
        result = evaluate(read(saved), measured)
        summarize({name: (original, proposed, result)}, True)
        write(root / name / "audit.json", result)
        print(name, "checked", len(result["records"]), flush=True)


def aggregate(root=ROOT, store=False, full=False):
    data = {
        k: (original_data(k)[0], read(root / k / "search.json"), read(root / k / "audit.json"))
        for k in NAMES
    }
    result = dict(
        format="nullbench-long/1",
        protocol=lock(),
        sources={k: digest([v[1], v[2]]) for k, v in data.items()},
        **summarize(data, full),
    )
    require(result["counts"]["groups"] == 7, "missing long records")
    if store:
        write(root / "summary.json", result)
    require(read(root / "summary.json") == result, "changed long study")
    print(canonical(result))
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--driver", choices=NAMES)
    p.add_argument("--archive", type=Path)
    p.add_argument("--download", action="store_true")
    p.add_argument("--select", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--summary", action="store_true")
    p.add_argument("--full", action="store_true")
    a = p.parse_args()
    if a.driver:
        require(not a.summary and not a.full, "choose run or aggregate")
        run(a.driver, a.out, a.archive, a.download, a.select)
    else:
        require(not (a.archive or a.download or a.select), "specify a recording")
        aggregate(a.out, a.summary, a.full)
