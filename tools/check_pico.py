"""Cross-runtime test of the portable MicroPython decision program."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from nullbench.model import read, require, save

SOURCE = Path("instruments/pico/nullbench_pico.py")


def harness():
    raw = read("bench/archives/adc/witness-rows.json")
    expected = read("results/adc.json")
    blocks = [
        SOURCE.read_text(),
        """
def off():
    global stopped
    stopped=True
def measure(level):
    return samples[level]
""",
    ]
    for name, table in raw.items():
        info = expected["records"][name]
        levels = {int(k): v for k, v in table.items()}
        blocks.append(f"""samples={levels!r}
stopped=False
r=execute(measure, off)
assert stopped
assert r['legacy']==['pass']*5
assert r['added']=={info["added"]["decision"]!r}
assert [r['rows'][10][0],r['rows'][11][0]]=={info["added"]["duty"]!r}
print('{name}',r['added'],r['rows'][10][0],r['rows'][11][0])
""")
    blocks.append("""
def bad(level):
    return [0]*12
stopped=False
try:
    execute(bad,off)
except ValueError:
    pass
else:
    raise RuntimeError("clipped samples accepted")
assert stopped
print("interrupted and off")
""")
    return "\n".join(blocks)


def run(destination, mpy=None, cross=None):
    Path(".work").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as folder:
        test = Path(folder) / "measure.py"
        test.write_text(harness())

        def output(exe):
            result = subprocess.run(
                [str(exe), str(test)], text=True, capture_output=True, timeout=90
            )
            if result.returncode:
                raise ValueError(f"{exe} error {result.returncode} {result.stdout} {result.stderr}")
            return result.stdout.splitlines()

        expected = output(sys.executable)
        if mpy:
            require(output(mpy) == expected, "MicroPython and CPython disagree")
        if cross:
            target = Path(folder) / "board.mpy"
            subprocess.run(
                [str(cross), "-march=armv6m", "-o", str(target), str(SOURCE)],
                check=True,
                timeout=90,
            )
            require(
                target.read_bytes()[:1] == b"M",
                "cross compiler did not produce MicroPython bytecode",
            )
        version = None
        cross_version = None
        if mpy:
            version = subprocess.check_output(
                [str(mpy), "-c", "import sys;print(sys.implementation.version)"],
                text=True,
                timeout=15,
            ).strip()
        if cross:
            cross_version = (
                subprocess.check_output([str(cross), "--version"], text=True, timeout=15)
                .strip()
                .split(";")[-1]
                .strip()
            )
        print(*expected, sep="\n")
        if destination:
            save(
                destination,
                {
                    "program_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                    "compared_unix_micropython": bool(mpy),
                    "armv6m_bytecode_compiled": bool(cross),
                    "observations": expected,
                    "micropython": version,
                    "cross_format": cross_version,
                    "target": "armv6m" if cross else None,
                    "live_board": False,
                },
            )
        return expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--micropython", type=Path)
    parser.add_argument("--cross", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    run(args.out, args.micropython, args.cross)
