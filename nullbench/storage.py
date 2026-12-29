"""A write-once export used by campaigns and archival imports."""

import os
import tempfile
import zipfile
from pathlib import Path

from .model import require


def put_once(dest, raw):
    """Write a whole byte string once. Detect conflicting or interrupted runs."""
    if dest.exists():
        require(not dest.is_symlink() and dest.read_bytes() == raw, f"refusing to replace {dest}")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".pending-", dir=dest.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, dest)
    finally:
        Path(tmp).unlink(missing_ok=True)
    require(dest.read_bytes() == raw, "export did not persist")
    return True


def put(z, name, content):
    info = zipfile.ZipInfo(name, (2026, 12, 28, 0, 0, 0))
    info.external_attr = 0o100644 << 16
    z.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def decision_table(path):
    """Read derived classifications in the local compressed or public text format."""
    import gzip

    from .model import decode, read

    require(path.name.endswith(".json.gz"), "expected a decision table")
    alternate = path.with_suffix("")
    if path.is_file():
        table = decode(gzip.decompress(path.read_bytes()))
        if alternate.exists():
            require(read(alternate) == table, "different text and compressed classifications")
        return table
    return read(alternate)
