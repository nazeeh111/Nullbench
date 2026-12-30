"""Adaptive peak search on complex impedance. Fits propose, measurements decide.

Uses NumPy for the passive fits. Inputs are only public frequency limits,
measured quadratures, the quality check and a fixed resistance scale.
"""

from __future__ import annotations

import math

from nullbench.model import require


def gaps(low, high, observed):
    menu = [i for i in range(low, high + 1) if i not in observed]
    if not menu:
        return None
    return max(menu, key=lambda h: (min(abs(math.log(h / x)) for x in observed), h))


def atoms(frequencies, centers, quality):
    w = frequencies[:, None] / centers
    return 1 / (1 + 1j * quality * (w - 1 / w))


def modes(f, z, menu, cap, penalty):
    """Greedy nonnegative modal fits with a refit after every selection.

    One column is the impedance of a parallel RLC with unit peak resistance.
    A series resistor and a winding inductance are nuisance parameters.
    """
    import numpy as np

    centers = np.geomspace(menu[0], menu[-1], 144)
    cs, qs = np.meshgrid(centers, np.geomspace(0.65, cap, 9))
    cs = cs.ravel()
    qs = qs.ravel()
    raw = atoms(f, cs, qs)
    bank = np.vstack((raw.real, raw.imag))
    response = np.r_[z.real, z.imag]
    base = np.zeros((2 * len(f), 2))
    base[: len(f), 0] = 1.0
    base[len(f) :, 1] = f / f.max()
    keep = []
    weight = np.ones(len(cs), bool)
    for _ in range(min(3, len(f) - 2)):
        x = np.hstack((base, bank[:, keep]))
        lam = np.diag([1e-8, 1e-8] + [penalty] * len(keep))
        gram = x.T @ x + lam
        fixed = np.linalg.solve(gram, x.T @ response)
        projections = x.T @ bank
        cross = np.linalg.solve(gram, projections)
        den = np.sum(bank * bank, axis=0) + penalty - np.sum(cross * projections, axis=0)
        gain = (response - x @ fixed) @ bank
        size = gain / np.maximum(den, 1e-15)
        trial = fixed[:, None] - cross * size
        good = (
            (size > 0)
            & (size < 65)
            & weight
            & (trial[0] > 0.14)
            & (trial[0] < 1.8)
            & (trial[1] > -0.25)
        )
        if keep:
            good &= np.all(trial[2:] >= 0, axis=0)
        if not good.any():
            return
        # Round only for the selection order. Keep each voltage unrounded.
        drop = np.where(good, np.round(gain * size, 10), -1)
        selected = int(drop.argmax())
        if drop[selected] < 1e-7:
            return
        keep.append(selected)
        weight &= np.abs(np.log(cs / cs[selected])) > 0.11
        coefficients = np.r_[trial[:, selected], size[selected]]
        v = atoms(menu, cs[keep], qs[keep])
        predicted = (
            coefficients[0]
            + 1j * np.maximum(0, coefficients[1]) * menu / f.max()
            + v @ coefficients[2:]
        )
        y = (
            coefficients[0]
            + 1j * np.maximum(0, coefficients[1]) * f / f.max()
            + raw[:, keep] @ coefficients[2:]
        )
        rms = float(np.sqrt(np.mean(abs(y - z) ** 2)))
        yield predicted, rms


def rational(f, z, menu):
    """A separate low-order complex fit with real coefficients."""
    import numpy as np

    scale = math.sqrt(float(min(f) * max(f)))
    at = lambda freq: (1j * freq - scale) / (1j * freq + scale)
    w = at(f)
    for n in range(2, min(6, len(f) - 1) + 1):
        basis = w[:, None] ** np.arange(n + 1)
        rows = np.hstack((basis, -z[:, None] * basis[:, 1:]))
        matrix = np.vstack((rows.real, rows.imag, 1e-6 * np.eye(2 * n + 1)))
        rhs = np.r_[z.real, z.imag, np.zeros(2 * n + 1)]
        p = np.linalg.lstsq(matrix, rhs, rcond=1e-11)[0]

        def apply(x):
            a = at(x)[:, None] ** np.arange(n + 1)
            d = 1 + a[:, 1:] @ p[n + 1 :]
            return (a @ p[: n + 1]) / np.where(np.abs(d) > 1e-12, d, 1e-12)

        obs = apply(f)
        pred = apply(menu)
        rms = float(np.sqrt(np.mean(abs(obs - z) ** 2)))
        if np.isfinite(pred).all():
            yield pred, rms


def suggest(old, observed, scale, method="adaptive"):
    """Return exactly one new integer frequency or None. No labels, device ID or metadata."""
    require(method in ("adaptive", "rational", "gaps") and 0 < scale < 10000, "invalid search")
    low, high = old[0], old[-1]
    require(
        20 <= low < high <= 640
        and set(old) <= set(observed)
        and all(type(h) is int and low <= h <= high for h in observed),
        "unexpected acquisition",
    )
    if method == "gaps":
        return gaps(low, high, observed)
    import numpy as np

    round_no = len(observed) - len(old)
    good = sorted((h, x, y) for h, (x, y, c) in observed.items() if c >= 0.95)
    if len(good) < 4 or round_no in (3, 6):
        return gaps(low, high, observed)
    f = np.asarray([p[0] for p in good], dtype=float)
    z = np.asarray([complex(a, b) for _, a, b in good]) / scale
    require(np.isfinite(z).all(), "invalid impedance")
    axis = np.arange(low, high + 1, dtype=float)
    spacing = np.min(np.abs(np.log(axis[:, None] / np.array(list(observed)))), axis=1)
    if not np.any(spacing > 0):
        return None
    predictions = []

    def accept(group, importance):
        for pred, rms in group:
            # Large nonphysical oscillations can steer a search poorly.
            reliability = importance / (0.08 + rms)
            values = np.clip(abs(pred), 0, 7)
            rewards = (np.minimum(values, 3.1) / 3.1) ** 3 + np.minimum(
                np.maximum(values - 3.1, 0), 1
            )
            rewards = np.where(pred.real > 0, rewards, 0)
            predictions.append((reliability, rewards))

    accept(rational(f, z, axis), 1)
    if method == "adaptive":
        for cap, weight in [(4, 0.0015), (12, 0.0003), (45, 2e-5)]:
            accept(modes(f, z, axis, cap, weight), 1.35)
    if not predictions:
        return gaps(low, high, observed)
    amplitudes = np.stack([p[1] for p in predictions])
    avg = np.average(amplitudes, weights=[p[0] for p in predictions], axis=0)
    exploration = 0.20 * np.std(amplitudes, axis=0) + 0.08 * np.max(amplitudes, axis=0)
    preference = (avg + exploration) * (1 - np.exp(-spacing / 0.045)) + 0.11 * np.minimum(
        1, spacing / 0.4
    )
    best = max(
        (round(float(score), 8), int(h))
        for score, h in zip(preference, axis, strict=True)
        if int(h) not in observed
    )
    return best[1]
