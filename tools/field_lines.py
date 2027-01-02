"""Recover repeating impacts from a single acceleration vector and shaft speed.

Only numerical arrays reach the selector. No device identifier, condition,
life fraction, filename or inspection tag is an argument.
"""

from __future__ import annotations

import math

from nullbench.model import require

BALL = {"outer": 3.055, "inner": 4.945, "element": 3.994}
ROLLER = {"outer": 7.10, "inner": 8.90, "element": 8.39}
WIDTH = {"outer": 0.014, "inner": 0.014, "element": 0.034}
KAT_BANDS = ((900, 5000), (4800, 11200), (10800, 19000), (17000, 28000))
IMS_BANDS = ((800, 4000), (3200, 6800), (5750, 9600))


def amplitudes(values, fs, bands):
    """Spectra of carrier-band energy. Discard edge transients before windowing."""
    import numpy as np

    x = np.asarray(values, dtype=float)
    n = len(x)
    require(x.ndim == 1 and n >= fs // 3 and np.isfinite(x).all(), "invalid trace")
    x = x - np.mean(x)
    require(np.dot(x, x) > 0, "constant trace")
    taps = max(16, n // 24)
    f = np.fft.rfftfreq(n, 1 / fs)
    spectrum = np.fft.rfft(x)
    result = []
    for lo, hi in bands:
        # Smooth shoulders on a one-sided pass band, then shift to
        # complex baseband without throwing away any envelope phase.
        require(0 < lo < hi <= fs / 2, "invalid carrier")
        alpha = np.clip(np.minimum(f - lo, hi - f) / ((hi - lo) * 0.085), 0, 1)
        analytic = np.zeros(n, dtype=complex)
        analytic[: len(f)] = spectrum * np.sin(0.5 * np.pi * alpha) ** 2
        data = abs(np.fft.ifft(analytic)[taps:-taps]) ** 2
        data = np.minimum(data, np.quantile(data, 0.999))
        data -= np.mean(data)
        # Average to at least 8 kHz before computing the impact spectrum.
        step = max(1, fs // 8192)
        data = data[: len(data) // step * step].reshape(-1, step).mean(axis=1)
        window = np.hanning(len(data))
        length = 1 << (2 * len(data) - 1).bit_length()
        power = abs(np.fft.rfft(data * window, length)) ** 2
        result.append(power)
    return np.vstack(result), fs / (step * length), len(data) * step / fs


def peaks(power, spacing, duration, speed, order, width):
    """Choose one fractional slip for a whole family, never one per harmonic."""
    import numpy as np

    order_range = np.linspace(order * (1 - width), order * (1 + width), 81)
    harmonics = np.arange(1, 8)
    f = order_range[:, None] * speed * harmonics
    center = np.rint(f / spacing).astype(int)
    # Local background uses matched shoulders. Keep the centre narrow
    # enough to distinguish impacts from shaft-synchronous rotation.
    radius = round(max(0.34 * speed, 5 / duration) / spacing)
    guard = max(2, round(2.5 / duration / spacing))
    steps = np.arange(guard, radius + 1)
    near = center[:, :, None] + np.r_[-steps, steps]
    require(near.min() > 0 and near.max() < power.shape[1], "frequency out of band")
    background = np.median(power[:, near], axis=-1)
    level = 10 * np.log10((power[:, center] + 1e-60) / np.maximum(background, 1e-60))
    shaft = abs(f / speed - np.rint(f / speed)) * speed
    score = np.where(shaft[None, :, :] * duration >= 1.42, np.clip(level, 0, 42), 0)
    # Prefer a comb of repeatable, non-synchronous lines. A single
    # very large interferer cannot alone pass this rule.
    strongest = np.sort(score, axis=2)[:, :, -4:]
    value = np.mean(strongest, axis=2)
    enough = (strongest[:, :, 1] >= 9) & (score[:, :, :3].max(axis=2) >= 8)
    value = np.where(enough, value, 0)
    k, j = np.unravel_index(int(np.argmax(value)), value.shape)
    return dict(
        score_mdb=round(1000 * float(value[k, j])),
        order_ppm=round(1e6 * float(order_range[j])),
        hz_milli=round(float(f[j, 0]) * 1000),
        carrier=int(k),
        harmonics_mdb=[round(1000 * float(x)) for x in score[k, j]],
    )


def detect(values, fs, speed, ball):
    """With an ambiguous historical sample clock, search one wider order range."""
    require(10 < speed < 40 and fs in (64000, 20480), "unsupported acquisition")
    p, step, duration = amplitudes(values, fs, KAT_BANDS if ball else IMS_BANDS)
    return {
        k: peaks(p, step, duration, speed, o, WIDTH[k] if ball else WIDTH[k] + 0.02)
        for k, o in (BALL if ball else ROLLER).items()
    }


def check_tone(values, fs, frequency, band):
    """Direct sine/cosine sums on time-domain differentiated energy, with side controls.

    This check uses no spectral demodulation, no harmonic selection, no
    access to a hidden label and no re-optimization of frequency.
    """
    import numpy as np

    signal = np.asarray(values, dtype=float)
    require(signal.ndim == 1 and np.all(np.isfinite(signal)), "bad confirmation")
    # A real time-domain FIR is separate from the discovery band transform.
    low, high = band
    k = np.arange(-48, 49)
    kernel = (
        np.sinc(2 * high * k / fs) * 2 * high / fs - np.sinc(2 * low * k / fs) * 2 * low / fs
    ) * np.hanning(len(k))
    x = np.convolve(signal, kernel, mode="valid")
    stride = max(1, fs // 5000)
    x = x[: len(x) // stride * stride].reshape(-1, stride)
    envelope = np.sqrt(np.mean(x * x, axis=1))
    y = (envelope - np.mean(envelope)) * np.hanning(len(envelope))
    time = np.arange(len(y)) * stride / fs
    resolution = fs / (len(y) * stride)
    power = []
    for j in range(1, 8):

        def energy(offset):
            v = np.sum(y * np.exp(2j * np.pi * (j * frequency + resolution * offset) * time))
            return float(v.real * v.real + v.imag * v.imag)

        middle = energy(0)
        ref = np.median([energy(offset) for offset in (-12, -9, -6, -3, 3, 6, 9, 12)])
        power.append(round(1000 * 10 * math.log10((middle + 1e-60) / max(ref, 1e-60))))
    return dict(lines_mdb=power, above_6db=sum(v >= 6000 for v in power))
