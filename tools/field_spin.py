"""Numerical adapters for independently inspected machinery records."""

from __future__ import annotations

import io

from nullbench.model import require
from tools.field_mat import parse


def motor(blob, name):
    import numpy as np

    data = parse(blob, name[:-4])
    channels = {v["Name"].data: v for v in data["Y"].data}
    require(
        len(channels) == 7 and "vibration_1" in channels and "speed" in channels, "wrong channels"
    )

    def samples(k):
        a = channels[k]
        f = 4000 if k == "speed" else 64000
        length = len(a["Data"].data)
        require(abs(length - f * 4) <= 64, "wrong span")
        y = np.asarray(a["Data"].vector(), dtype=float)
        require(np.all(np.isfinite(y)), "bad samples")
        return y

    speed = samples("speed")
    return dict(
        rps=float(np.median(speed)) / 60,
        signal=samples("vibration_1"),
        currents=(samples("phase_current_1"), samples("phase_current_2")),
    )


def stand(raw):
    import numpy as np

    rows = np.loadtxt(io.BytesIO(raw), comments=None)
    require(rows.shape == (20480, 4) and np.isfinite(rows).all(), "invalid Cincinnati recording")
    return rows.T


def impulses(x, fs, hz, scale):
    """A diagnostic sensitivity control, always excluded from the physical score."""
    import numpy as np

    waves = np.zeros(len(x))
    indices = np.rint(np.arange(0.012, len(x) / fs, 1 / hz) * fs).astype(int)
    waves[indices[indices < len(waves)]] = 1
    t = np.arange(fs // 200) / fs
    ring = np.exp(-t * 1900) * np.cos(2 * np.pi * 0.24 * fs * t)
    return x + scale * np.std(x) * np.convolve(waves, ring)[: len(x)]


def pilot(folder):
    from tools.field_lines import BALL, IMS_BANDS, KAT_BANDS, ROLLER, check_tone, detect
    from tools.field_source import Archive

    a = Archive("pader", folder)
    key = "N15_M07_F10_K001_1.mat"
    item = motor(a.get(key), key)
    b = Archive("ims", folder)
    initial = stand(b.get(sorted(b.prefix)[0]))
    for tag, values, fs, speed, kind in [
        ("healthy", item["signal"][:256000], 64000, item["rps"], True),
        *[("initial-" + str(i), v, 20480, 2000 / 60, False) for i, v in enumerate(initial)],
    ]:
        records = [("base", values)]
        for k, h in (BALL if kind else ROLLER).items():
            records.append((k, impulses(values, fs, h * speed, 1.35)))
        for label, y in records:
            lines = detect(y, fs, speed, kind)
            key = max(lines, key=lambda k: lines[k]["score_mdb"])
            winning = lines[key]
            proof = check_tone(
                y,
                fs,
                winning["hz_milli"] / 1000,
                (KAT_BANDS if kind else IMS_BANDS)[winning["carrier"]],
            )
            print(
                tag,
                label,
                key,
                [r["score_mdb"] for r in lines.values()],
                winning["hz_milli"],
                proof["above_6db"],
                flush=True,
            )
