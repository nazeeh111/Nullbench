"""Public study input verification, local or explicit read-only downloads."""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from nullbench.model import digest, read, require
from nullbench.storage import put_once

CATALOGS = {
    "nasa": "01617f0432e166b1d77ee01aa5e6520744db27aa943fa2873dc64bad802718a6",
    "pader": "dbfae4bba8ec8a8b45ac6d5dc772aa421a88d133618ecbfd09a1b2a413e19fa8",
    "ims": "4633de0f6210ee7dcf154f137fba42f5535b238d6c9624f07abdcde64e73b12f",
    "bb": "d22e871eb533ae977ff3b66a09c22943c10a1051c9dbde4f2ea5a6899427d624",
}
ROOT = Path("output/field")
MAX = 24 * 1024**2


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def publish(path, content, check=False):
    """Local write-once record. Check mode never writes."""
    p = Path(path)
    raw = encode(content)
    require(not p.is_symlink(), "symlink output")
    if not check:
        put_once(p, raw)
    require(p.is_file() and p.read_bytes() == raw, "different receipt " + str(p))


def frozen(key, paths):
    return dict(
        format="nullbench-field-protocol/1",
        experiment=key,
        files={
            p: sha(Path(p).read_bytes())
            for p in sorted(
                set(paths) | {"tools/field_source.py", "nullbench/model.py", "nullbench/storage.py"}
            )
        },
    )


def lock(record, key):
    require(read("bench/field-" + key + "-lock.json") == record, "different locked protocol")
    return digest(record)


class Archive:
    def __init__(self, key, source=None):
        require(key in CATALOGS, "unknown archive")
        data = read("bench/field-" + key + ".json")
        require(digest(data) == CATALOGS[key], "changed file catalog")
        self.url = (
            "https://raw.githubusercontent.com/" + data["source"] + "/" + data["revision"] + "/"
        )
        self.entries = data["files"]
        self.path = Path(source) if source is not None else None
        self.key = key
        self.prefix = {}
        for name, pin in self.entries.items():
            k = Path(name).name
            require(
                0 < pin["bytes"] <= MAX
                and k not in self.prefix
                and not Path(name).is_absolute()
                and ".." not in Path(name).parts,
                "invalid member",
            )
            self.prefix[k] = name

    def verify(self, name, raw):
        info = self.entries[self.prefix[name]]
        contents = b"blob " + str(len(raw)).encode() + b"\0" + raw
        require(
            len(raw) == info["bytes"] and hashlib.sha1(contents).hexdigest() == info["blob"],
            "different public input " + name,
        )
        return raw

    def get(self, name):
        require(name in self.prefix, "unknown measurement")
        key = self.prefix[name]
        n = self.entries[key]["bytes"]
        if self.path is not None:
            choices = [self.path / key, self.path / name, self.path / (self.key + "-" + name)]
            available = [p for p in dict.fromkeys(choices) if p.exists()]
            require(len(available) == 1, "supply one local copy of " + name)
            p = available[0]
            require(
                p.is_file()
                and not p.is_symlink()
                and p.stat().st_size == n
                and p.resolve().is_relative_to(self.path.resolve()),
                "wrong measurement file",
            )
            return self.verify(name, p.read_bytes())
        for attempt in range(3):
            try:
                url = self.url + urllib.parse.quote(key)
                with urllib.request.urlopen(url, timeout=90) as r:
                    require(r.status == 200, "incomplete member")
                    return self.verify(name, r.read(n + 1))
            except (TimeoutError, urllib.error.URLError) as e:
                if attempt == 2 or isinstance(e, urllib.error.HTTPError) and 400 <= e.code < 500:
                    raise

    def stream(self, names, workers=3):
        # Bound concurrent bytes, preserve deterministic processing order.
        require(1 <= workers <= 6, "invalid concurrency")
        names = list(names)
        with ThreadPoolExecutor(workers) as pool:
            for k in range(0, len(names), workers):
                for name, blob in zip(
                    names[k : k + workers], pool.map(self.get, names[k : k + workers]), strict=True
                ):
                    yield name, blob
