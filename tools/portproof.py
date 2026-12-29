"""Rational proof of all frequency intervals for modifications of a loaded port.

The C++ scanner eliminates every modified network independently. This checker
uses an exact identity with one additional reference load, so the expensive
spanning-forest computation need only run twice per parent network.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import math
from functools import lru_cache
from pathlib import Path

from nullbench.forest import TAU, Response
from nullbench.model import Spec, canonical, decode, digest, read, require
from nullbench.storage import put_once
from tools.population import ROOT, fingerprint, inputs, keyset, load_grid

CACHED = Path(".work/enumeration-exact")


def network_port(ref):
    names = {p[0] for p in ref}
    terminal = next(f"R{k}" for k in range(1, 22) if f"R{k}" not in names)
    first = Response.from_net(ref)
    loaded = Response.from_net([*ref, [terminal, "out", "0", 1]])
    # Both transfers share the output-rooted numerator. The existing
    # normalization may introduce a scalar and a power of s.
    a, b = first.numerator, loaded.numerator
    i = next(k for k, v in enumerate(a) if v)
    j = next(k for k, v in enumerate(b) if v)
    count = max(len(a) + j, len(b) + i)

    def adjust(x, n, factor):
        return (0,) * n + tuple(factor * t for t in x) + (0,) * (count - len(x) - n)

    N = adjust(a, j, b[j])
    require(N == adjust(b, i, a[i]), "reference numerators differ")
    D = adjust(first.denominator, j, b[j])
    B = adjust(loaded.denominator, i, a[i])
    # With a one-ohm test shunt, B / D = 1 + Zout / 1 ohm.
    Z = tuple(x - y for x, y in zip(B, D, strict=True))
    g = math.gcd(*N, *D, *Z)
    return tuple(tuple(k // g for k in vector) for vector in [N, D, Z])


@lru_cache(None)
def factors(n):
    return tuple(TAU.numerator ** (2 * i) * TAU.denominator ** (2 * (n - i - 1)) for i in range(n))


def products(p):
    # Equal degrees after padding allow a common positive denominator.
    result = [0] * len(p)
    for i, a in enumerate(p):
        for j in range(i % 2, len(p), 2):
            k = (i + j) // 2
            result[k] += a * p[j] * (-1 if (k + j) % 2 else 1)
    return tuple(a * b for a, b in zip(result, factors(len(p)), strict=True))


def technique(port, extra):
    N, D, Z = port
    R, L, C = extra
    r = R[-1]
    l = round(L[-1] * 1e6)
    c = round(C[-1] * 1e12)
    require(
        type(r) is int and l / 1e6 == L[-1] and c / 1e12 == C[-1] and C[2] in ("in", "0"),
        "unexpected component resolution",
    )

    # Multiply the entire ratio by 10^18 times sC to clear branch impedance.
    def append(u, attach):
        k = [0] * (len(u) + 2)
        for i, x in enumerate(u):
            k[i] += 10**18 * x
            k[i + 1] += 10**6 * c * (r * x + attach * Z[i])
            k[i + 2] += c * l * x
        return tuple(k)

    num = append(N, int(C[2] == "in"))
    den = append(D, 1)
    scale = math.gcd(*num, *den)
    num, den = tuple(x // scale for x in num), tuple(x // scale for x in den)
    p, q = products(num), products(den)
    small = math.gcd(*p, *q)
    return Response(0, num, den, tuple(v // small for v in p), tuple(v // small for v in q))


def identical(a, b):
    def multiply(x, y):
        prod = [0] * (len(x) + len(y) - 1)
        for i, u in enumerate(x):
            for j, v in enumerate(y):
                prod[i + j] += u * v
        return prod

    return multiply(a.numerator, b.denominator) == multiply(b.numerator, a.denominator)


def prove(spec, r):
    result = {}
    n = 0
    for recipe in spec.recipes:
        ranges = []
        for band in spec.bands:
            intervals, nodes = r.partition(band, recipe.guard)
            n += nodes
            ranges.extend(intervals)
        result[recipe.name] = ranges
    return result, n


def family(data, cache):
    s = Spec.parse(data["spec"])
    port = network_port(data["reference"])
    networks = keyset(data)
    keys = list(networks)
    model_id = digest(data)
    amount = 0
    rows = {}
    for offset in range(0, len(keys), 112):
        subset = keys[offset : offset + 112]
        fp = cache / f"{s.name}-{offset:04}.json.gz"
        binding = digest([model_id, subset, port])
        if fp.exists():
            sample = decode(gzip.decompress(fp.read_bytes()))
            block = sample["rows"]
            require(
                sample["request"] == binding
                and digest([block, sample["nodes"]]) == sample["hash"]
                and set(block) == set(subset),
                "mismatched proof batch",
            )
            amount += sample["nodes"]
        else:
            block = {}
            nodes = 0
            for i, key in enumerate(subset):
                net = networks[key]
                r = technique(port, net[-3:])
                if not i:
                    require(
                        identical(r, Response.from_net(net)),
                        "direct forest cross-product disagrees",
                    )
                grid, visited = prove(s, r)
                nodes += visited
                block[key] = grid
            result = dict(request=binding, nodes=nodes, rows=block, hash=digest([block, nodes]))
            put_once(fp, gzip.compress(canonical(result).encode(), mtime=0))
            amount += nodes
        rows.update(block)
        if len(rows) % 560 == 0:
            print(s.name, len(rows), flush=True)
    print("Rational", s.name, len(rows), amount, flush=True)
    return dict(input_id=model_id, rows=rows, interval_nodes=amount, port_id=digest(port))


def run(root, cache, precompute=False, check=False):
    context = dict(
        lock=fingerprint(), proof_source=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    )
    require(context["lock"] == read(root / "lock.json"), "grid lock changed")
    put_once(cache / "request.json", (canonical(context) + "\n").encode())
    output = {}
    for data in inputs():
        packet = family(data, cache)
        name = data["spec"]["name"]
        if not precompute:
            external = load_grid(root, data)
            if external["rows"] != packet["rows"]:
                for key, records in external["rows"].items():
                    require(records == packet["rows"][key], f"raw grid disagreement {name} {key}")
            output[name] = dict(
                grid_id=digest(external),
                port_id=packet["port_id"],
                intervals_id=digest(packet["rows"]),
                networks=len(packet["rows"]),
                interval_nodes=packet["interval_nodes"],
            )
    if precompute:
        return
    record = dict(
        format="nullbench-port-proof/1",
        context=context,
        families=output,
        total=sum(d["networks"] for d in output.values()),
        nodes=sum(d["interval_nodes"] for d in output.values()),
    )
    require(record["total"] == 20944, "unexpected census")
    dest = root / "polynomial-audit.json"
    if not check:
        put_once(dest, (canonical(record) + "\n").encode())
    require(read(dest) == record, "range audit changed")
    print(
        "Identical classifications", record["total"], "networks", record["nodes"], "interval nodes"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--cache", type=Path, default=CACHED)
    p.add_argument(
        "--precompute",
        action="store_true",
        help="generate proof batches while a grid is being collected",
    )
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    run(a.out, a.cache, a.precompute, a.check)
