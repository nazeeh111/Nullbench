"""One bounded ADC screen on a dedicated filtered PWM fixture.

Importing this module does not configure pins. Read docs/BENCH.md first.
No host commands are accepted while the run is in progress.
"""

ORIGINAL = (2048, 8192, 16384, 24576, 30720)
NORMALIZED = 4098
ADVANCE = 48
PROTOCOL = "nullbench-pico/1"


def board_id():
    import machine
    import binascii
    return binascii.hexlify(machine.unique_id()).decode()


def _half_medians(samples):
    if len(samples) != 12 or any(type(x) is not int or x < 0 or x > 4095 for x in samples):
        raise ValueError("invalid samples")
    if min(samples) == 0 or max(samples) == 4095 or max(samples) - min(samples) > 24:
        raise ValueError("clipped or unstable samples")
    a = sorted(samples[:6])
    b = sorted(samples[6:])
    return [a[2] + a[3], b[2] + b[3]]


def _pair(rows, read, duty):
    if duty < 128 or duty + ADVANCE >= 32640:
        raise ValueError("pair outside the interior")
    steps = (duty, duty + ADVANCE)
    medians = []
    for level in steps:
        values = read(level)
        medians.append(_half_medians(values))
        rows.append([level, values])
    # Twice each change, with a one-half-code guard about a two-code minimum.
    changes = [medians[1][i] - medians[0][i] for i in (0, 1)]
    if max(changes) + 1 < 4:
        return "fail"
    if min(changes) - 1 >= 4:
        return "pass"
    return "uncertain"


def execute(read, shutdown):
    rows = []
    checks = []
    try:
        for duty in ORIGINAL:
            checks.append(_pair(rows, read, duty))
        added = None
        if all(x == "pass" for x in checks):
            offset = ORIGINAL[0] - 2 * sum(_half_medians(rows[0][1]))
            added = _pair(rows, read, NORMALIZED + offset)
        return {"format": PROTOCOL, "legacy": checks, "added": added, "rows": rows}
    finally:
        shutdown()


def run(expected_id):
    """Run only after the operator has verified the dedicated fixture."""
    import machine
    import time
    import sys

    if sys.platform != "rp2" or expected_id != board_id():
        raise ValueError("board identity does not match")
    adc = machine.ADC(machine.Pin(26))
    pin = machine.Pin(21, machine.Pin.OUT, value=0)
    pwm = None
    try:
        # Approximate the original 15-bit jig's clock / 65536 carrier.
        hz = (machine.freq() + 32768) // 65536
        pwm = machine.PWM(pin, freq=hz, duty_u16=0)
        actual = pwm.freq()
        if abs(actual - hz) > 2:
            raise ValueError("PWM frequency readback")
        previous = 0

        def read(level):
            nonlocal previous
            pwm.duty_u16(2 * level)
            # Sparse visits have longer settling than a single ramp tick.
            time.sleep_ms(1000 if abs(previous - level) > ADVANCE else 100)
            previous = level
            samples = []
            for unused in range(12):
                time.sleep_us(61)
                samples.append(adc.read_u16() >> 4)
            return samples

        def off():
            pwm.duty_u16(0)

        result = execute(read, off)
        result["board"] = expected_id
        result["carrier_hz"] = actual
        result["source"] = "board-reported, provenance unverified"
        return result
    finally:
        try:
            if pwm is not None:
                pwm.deinit()
        finally:
            machine.Pin(21, machine.Pin.OUT, value=0)
