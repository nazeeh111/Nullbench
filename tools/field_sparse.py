"""Find a minimum number of extra current samples for a measured low-voltage event.

The existing screen covers through index early. Unknown samples are charged
against the fixture's enforced maximum. Nothing here operates the fixture.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from nullbench.model import require

# Twice the trapezoidal area is in microamp milliseconds.
DENOM = 2 * 3_600_000 * 1_000_000
PARTS = 1_000_000


@dataclass(frozen=True)
class Contract:
    limit_mah: int
    nominal_a: int
    endpoint_uv: int = 2_700_000
    voltage_uv: int = 5_000
    current_ua: int = 20_000
    clock_ppm: int = 500

    def __post_init__(self):
        require(all(type(x) is int for x in vars(self).values()), "integer contract required")
        require(1 <= self.limit_mah <= 10000 and self.nominal_a in (1, 2, 4), "unknown fixture")
        require(
            2_000_000 <= self.endpoint_uv <= 3_000_000
            and 0 <= self.voltage_uv <= 50_000
            and 0 <= self.current_ua <= 100_000
            and 0 <= self.clock_ppm <= 10000,
            "unknown allowance",
        )

    @property
    def ceiling(self):
        return self.nominal_a * 1_050_000

    @property
    def limit(self):
        return self.limit_mah * 1000

    def upper(self, twice_area):
        return -(-(twice_area * (PARTS + self.clock_ppm)) // DENOM)


@dataclass(frozen=True)
class Event:
    """One crossing. No future readings, nominal capacity field or second sensor."""

    time: tuple[int, ...]
    start: int
    early: int
    terminal_uv: int

    def validate(self, spec):
        require(
            type(self.start) is int
            and type(self.early) is int
            and type(self.terminal_uv) is int
            and 1 <= self.start < self.early < len(self.time) - 1
            and self.start <= 8
            and self.time[0] == 0
            and self.time[self.start] <= 65000
            and self.time[self.early - 1] < self.time[self.start] + 30000 <= self.time[self.early],
            "invalid screen boundary",
        )
        require(
            all(type(x) is int for x in self.time)
            and all(0 < b - a <= 45000 for a, b in zip(self.time, self.time[1:])),
            "invalid clock",
        )
        require(
            500_000 <= self.terminal_uv and self.terminal_uv + spec.voltage_uv < spec.endpoint_uv,
            "uncertain voltage",
        )

    def weight(self, j):
        # Attribute the whole uncertain turn-on to the fixture ceiling.
        return self.time[min(j + 1, len(self.time) - 1)] - self.time[max(j - 1, self.start)]


def checked_reading(spec, reading):
    require(
        type(reading) is int
        and abs(reading - spec.nominal_a * PARTS) <= 85000
        and reading <= spec.ceiling + spec.current_ua,
        "invalid load",
    )
    return min(spec.ceiling, reading + spec.current_ua)


def estimate(spec: Contract, event: Event, observed: Mapping[int, int], *, idle_ms=0):
    """Evaluate a subset without seeing any unobserved current values.

    Use a direct interval sum. The design method below uses per-sample
    savings. Both implementations must return the same optimistic bound.
    """
    event.validate(spec)
    t = event.time
    require(
        all(type(j) is int and event.start <= j < len(t) for j in observed)
        and all(j in observed for j in range(event.start, event.early + 1)),
        "missing screen or invalid index",
    )
    require(
        type(idle_ms) is int and 0 <= idle_ms <= t[event.start - 1], "unsupported idle interval"
    )
    boundary = 2 * (spec.ceiling * t[event.start] - idle_ms * (spec.ceiling - 70000))
    upper = {j: checked_reading(spec, v) for j, v in observed.items()}
    for j in range(event.start + 1, len(t)):
        boundary += (upper.get(j - 1, spec.ceiling) + upper.get(j, spec.ceiling)) * (
            t[j] - t[j - 1]
        )
    return spec.upper(boundary)


def apply(spec, event, readings, chosen):
    require(len(event.time) == len(readings), "unpaired logger")
    require(
        len(set(chosen)) == len(chosen) and all(type(j) is int and j > event.early for j in chosen),
        "bad sample list",
    )
    # Freeze the acquisition ordinals. Stop early when the event arrives.
    take = [j for j in chosen if j < len(event.time)]
    data = {j: readings[j] for j in [*range(event.start, event.early + 1), *take]}
    value = estimate(spec, event, data)
    return dict(samples=len(take), upper_uah=value, reject=value < spec.limit)


def plan(spec, event, readings):
    """Return the shortest cardinality and a certificate excluding every smaller subset."""
    event.validate(spec)
    n = len(event.time)
    require(len(readings) == n, "unpaired experiment")
    base = 2 * spec.ceiling * event.time[-1]
    extra = []
    for j in range(event.start, n):
        saving = (spec.ceiling - checked_reading(spec, readings[j])) * event.weight(j)
        if j <= event.early:
            base -= saving
        elif saving > 0:
            extra.append((saving, j))
    extra.sort(key=lambda v: (-v[0], v[1]))
    initial = spec.upper(base)
    previous = None
    chosen = []
    for saving, index in extra:
        if spec.upper(base) < spec.limit:
            break
        previous = spec.upper(base)
        base -= saving
        chosen.append(index)
    value = spec.upper(base)
    certificate = apply(spec, event, readings, chosen)
    require(
        value == certificate["upper_uah"] and (previous is None or previous >= spec.limit),
        "invalid frontier",
    )
    if chosen:
        cheaper = apply(spec, event, readings, chosen[:-1])
        require(previous == cheaper["upper_uah"] and not cheaper["reject"], "invalid minimum")
    return dict(
        available=n - event.early - 1,
        selected=sorted(chosen),
        before_uah=initial,
        best_shorter_uah=previous,
        **certificate,
    )


def identify(trace, early, spec):
    """Validate the independent fixture assumptions on the complete historical prefix."""
    require(type(early) is int and trace.amperes == spec.nominal_a, "ineligible screen")
    start = next(j for j, p in enumerate(trace.current) if p > 500000)
    j = next(
        (
            k
            for k in range(early + 1, len(trace.time))
            if trace.volts[k] + spec.voltage_uv < spec.endpoint_uv
        ),
        None,
    )
    if j is None:
        return None
    t = trace.time[: j + 1]
    v = trace.volts[: j + 1]
    x = trace.current[: j + 1]
    event = Event(t, start, early, v[-1])
    event.validate(spec)
    require(
        len(x) == len(v) == len(t)
        and all(500000 <= p <= 4350000 for p in v)
        and all(abs(p) <= 50000 for p in x[:start]),
        "invalid trace",
    )
    for p in x[start:]:
        checked_reading(spec, p)
    return event, x
