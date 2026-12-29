"""Bind the transfer evaluation to the policy and public design protocol."""

import hashlib
from pathlib import Path

from nullbench.model import read, require, save

LOCK = Path("bench/policy-lock.json")
FILES = [
    "nullbench/agent.py",
    "nullbench/sandbox.py",
    "docs/PROTOCOL.md",
    "docs/CHALLENGE.md",
    "tools/development.py",
]


def fingerprint():
    return {
        str(p): hashlib.sha256(Path(p).read_bytes()).hexdigest()
        for p in FILES + sorted(Path("bench/specs/development").glob("*.json"))
    }


def verify():
    d = read(LOCK)
    require(d["files"] == fingerprint(), "policy or development inputs differ from evaluation lock")
    return d


if __name__ == "__main__":
    if LOCK.exists():
        print("Verified existing policy lock", verify()["challenge_seed"])
    else:
        require(
            not list(Path("bench/specs/heldout").glob("*.json")), "cannot freeze retrospectively"
        )
        save(
            LOCK,
            {
                "files": fingerprint(),
                "challenge_seed": 839651,
                "robustness_seeds": [17, 313, 2027],
                "random_baseline_seeds": [17, 313, 2027, 5779, 9127, 10289, 22307, 38111],
            },
        )
        print("Created", LOCK)
