"""Construct an auditable design neighbourhood, without looking at responses."""

from copy import deepcopy
from itertools import combinations, product

from .model import circuit, digest, load_case, require


def synthesize(space):
    require(
        space.keys() == {"format", "spec", "reference", "replace", "changes"}
        and space["format"] == "nullbench-space/1",
        "bad design space",
    )
    net = circuit(space["reference"])
    parts = {p[0]: i for i, p in enumerate(net)}
    choices = space["replace"]
    k = space["changes"]
    require(
        type(k) is int and 1 <= k <= 3 and type(choices) is dict and 1 <= len(choices) <= 18,
        "invalid change budget",
    )
    for p, x in choices.items():
        require(
            p in parts
            and isinstance(x, list)
            and 1 <= len(x) <= 128
            and len(set(x)) == len(x)
            and net[parts[p]][3] not in x,
            "invalid substitutions",
        )
    builds = {}
    for n in range(1, k + 1):
        for labels in combinations(sorted(choices), n):
            for values in product(*(choices[p] for p in labels)):
                candidate = deepcopy(net)
                for name, v in zip(labels, values):
                    candidate[parts[name]][3] = v
                circuit(candidate)
                name = "d" + digest(candidate)[:12]
                require(name not in builds and len(builds) < 256, "too many or duplicate builds")
                builds[name] = candidate
    out = dict(format="nullbench/1", spec=space["spec"], reference=net, builds=builds)
    load_case(out)
    return out


def delta(ref, net):
    before = {p[0]: p[1:] for p in ref}
    after = {p[0]: p[1:] for p in net}
    return {
        k: {"before": before.get(k), "after": after.get(k)}
        for k in sorted(before.keys() | after.keys())
        if before.get(k) != after.get(k)
    }
