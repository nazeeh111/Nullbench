"""Promote a measured witness only after both labs re-run an entire fixed plan."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .journal import initial
from .model import Tone, canonical, digest, load_case, read, require
from .plan import compile_plan
from .rp import confirm, inspect_capture
from .search import binding, replay


def fixed_from_capture(data, folder, prior=None, allow_synthetic=False):
    s, ref, _ = load_case(data)
    marker, receipt = inspect_capture(folder)
    require(
        allow_synthetic or marker["source"] == "instrument",
        "physical proposal requires an instrument capture",
    )
    p = marker["plan"]
    require(p["binding"] == binding(s, ref) and p["mode"] == "adaptive", "wrong search plan")
    derived = receipt["derived"]
    require(
        derived["outcome"] == "witness" and marker["profile"]["role"] == "dut",
        "no eligible candidate",
    )
    t = Tone(**derived["readings"][-1]["tone"])
    base = prior or initial(data)
    if p.get("format") == "nullbench-plan/2":
        require(digest(base) == p["prior_id"], "discovery used a different installed suite")
        installed = base["legacy"] + base["added"]
        result = derived["readings"]
        require(
            len(result) > len(installed)
            and [r["tone"] for r in result[: len(installed)]] == installed
            and all(r["verdict"] == "pass" for r in result[: len(installed)]),
            "discovery prerequisites incomplete",
        )
    require(t.to_dict() not in base["added"], "existing suite already contains witness")
    expanded = {**base, "added": [*base["added"], t.to_dict()]}
    require(
        replay(data, expanded, ref)["verdict"] == "pass",
        "proposal would reject the modeled reference",
    )
    return compile_plan(data, expanded)


def verified_extension(data, prior, paths):
    """Both labs must attest the same DUT, pass every current assertion,
    fail the sole added one and accept a separate control at every setting.
    """
    _, ref, _ = load_case(data)
    require(replay(data, prior, ref)["verdict"] == "pass", "prior rejects reference")
    agreement = confirm(paths)
    require(len(agreement["witnesses"]) == 1, "use exactly one decisive new witness")
    test = agreement["witnesses"][0]
    require(test not in prior["added"], "failure already in suite")
    extended = {**prior, "added": [*prior["added"], test]}
    expected = compile_plan(data, extended)
    require(
        agreement["plan"] == expected["id"],
        "replication must test exactly the prior suite plus one witness",
    )
    for path in paths:
        marker, receipt = inspect_capture(path)
        require(digest(marker["plan"]) == digest(expected), "plan mismatch")
        readings = receipt["derived"]["readings"]
        require(all(r["verdict"] == "pass" for r in readings[:-1]), "current suite did not pass")
        require(
            readings[-1]["verdict"]
            == ("pass" if marker["profile"]["role"] == "control" else "fail"),
            "wrong final decision",
        )
    return {
        "format": "nullbench-field/1",
        "prior_id": digest(prior),
        "agreement": agreement,
        "suite": extended,
    }


def publish_extension(data, prior, paths, destination):
    """Never overwrite an existing suite. Preserve previous version in its own file."""
    result = verified_extension(data, prior, paths)
    path = Path(destination)
    if path.exists():
        require(read(path) == result, "different field evidence already at this destination")
        return result
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".field-pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(canonical(result) + "\n")
            f.flush()
            os.fsync(f.fileno())
        require(read(tmp) == result, "field promotion failed readback")
        os.link(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    require(read(path) == result, "stored field promotion differs")
    return result


def load_suite(path):
    data = read(path)
    if data.get("format") == "nullbench-field/1":
        return data["suite"]
    return data
