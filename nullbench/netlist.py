"""Small passive SPICE interchange format. Never pass imported source to a simulator."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

from .model import circuit, load_case, read, require, slug

SCALE = {"": 0, "t": 12, "g": 9, "meg": 6, "k": 3, "m": -3, "u": -6, "n": -9, "p": -12, "f": -15}


def value(token):
    match = re.fullmatch(
        r"((?:[0-9]{1,15}(?:[.][0-9]{0,15})?|[.][0-9]{1,15})(?:e[+-]?[0-9]{1,3})?)(meg|[tgkmunpf]?)",
        token.lower(),
    )
    require(match, "expected a numeric passive value with an optional SPICE multiplier")
    return float(Decimal(match[1]).scaleb(SCALE[match[2]]))


def parse(text):
    """Accept named R/L/C lines and an optional single reference drive."""
    require(len(text) <= 64000 and text.isascii(), "expected an ASCII passive deck under 64 kB")
    ended = source = False
    parts = []
    for i, line in enumerate(text.splitlines(), 1):
        x = line.strip().lower()
        if not x or x.startswith("*"):
            continue
        require(not ended, f"data after .end at line {i}")
        if x == ".end":
            ended = True
            continue
        tokens = x.split()
        if tokens in (["vin", "in", "0", "ac", "1"], ["vin", "in", "0", "dc", "0", "ac", "1"]):
            require(not source, "duplicate input source")
            source = True
            continue
        require(
            len(tokens) == 4 and re.fullmatch("[rlc][0-9]{1,5}", tokens[0]),
            f"unsupported element or directive at line {i}",
        )
        name, a, b, v = tokens
        parts.append([name.upper(), a, b, value(v)])
    return circuit(parts)


def ingest(spec_path, reference, builds):
    spec = read(spec_path)
    nets = {}
    for f in builds:
        p = Path(f)
        k = slug(p.stem.lower())
        require(k not in nets, "duplicate build name")
        nets[k] = parse(p.read_text(encoding="ascii"))
    case = {
        "format": "nullbench/1",
        "spec": spec,
        "reference": parse(Path(reference).read_text(encoding="ascii")),
        "builds": nets,
    }
    load_case(case)
    return case
