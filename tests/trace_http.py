"""Exercise real HTTP decoding, local solving, calibration and download without opening a socket."""

from __future__ import annotations

import base64
import io
import subprocess
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

from nullbench.model import canonical, decode, require
from tools.trace_host import Local
from tools.trace_io import as_csv, template
from tools.trace_lab import view


class Request:
    def __init__(self, raw):
        self.request = raw
        self.sent = bytearray()

    def settimeout(self, seconds):
        require(0 < seconds < 30, "missing timeout")

    def makefile(self, mode, size):
        require(mode == "rb", "unexpected server stream")
        return io.BytesIO(self.request)

    def sendall(self, content):
        self.sent.extend(content)


def call(server, path, body=None, status=200, origin=None):
    auth = server.authority
    route = "GET" if body is None else "POST"
    header = [f"{route} {path} HTTP/1.1", "Host: " + auth, "Connection: close"]
    blob = body.encode("utf-8") if body is not None else b""
    if body is not None:
        header.extend(
            [
                "Origin: " + (origin or "http://" + auth),
                "Content-Type: application/json",
                "X-Nullbench: trace",
                f"Content-Length: {len(blob)}",
            ]
        )
    endpoint = Request(("\r\n".join(header) + "\r\n\r\n").encode("ascii") + blob)
    Local(endpoint, ("127.0.0.1", 29011), server)
    head, resp = bytes(endpoint.sent).split(b"\r\n\r\n", 1)
    require(
        int(head.split()[1]) == status
        and b"Cache-Control: no-store" in head
        and f"Content-Length: {len(resp)}".encode() in head,
        "bad wire result " + head[:80].decode(),
    )
    return resp.decode()


def exercise():
    default = view(live=True)
    server = SimpleNamespace(authority="127.0.0.1:30071", html=default.encode())
    require(call(server, "/") == default, "different HTTP document")
    call(server, "/outside", status=404)
    call(server, "/solve", "{}", 403, origin="null")
    files = template()
    initial = {"deck": files["reference.cir"], "csv": files["readings.csv"]}
    responses = []

    def send(payload, status=200):
        response = call(server, "/solve", canonical(payload), status)
        responses.append(dict(body=payload, status=status, reply=response))
        return decode(response)

    result = send(initial)
    trace = result["board"]["files"]["trace.json"]
    cal = send(dict(trace=trace, radius="0.00025"))
    require(decode(cal["receipt"])["best"]["indices"] == [6], "unexpected calibration choice")
    first = decode(result["board"]["files"]["dispatch.json"])["commands"][0]
    failed = as_csv([dict(**first, real=0.75, imag=0.001, radius=0.012)])
    new = send(dict(trace=trace, more=failed))
    require(
        decode(new["board"]["files"]["dispatch.json"])["purpose"] == "confirmation",
        "follow-up failure lost",
    )
    send(dict(deck="invalid", csv=initial["csv"]), 422)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(new["archive"]))) as z:
        require(
            z.testzip() is None
            and z.read("trace.json").decode() == new["board"]["files"]["trace.json"],
            "download differs",
        )
    Path(".work").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=".work", ignore_cleanup_errors=True) as directory:
        p = Path(directory)
        (p / "page.html").write_text(default)
        (p / "replies.json").write_text(canonical(responses))
        subprocess.run(
            ["node", "tests/trace.mjs", str(p / "page.html"), "", str(p / "replies.json")],
            check=True,
        )
    print("Local workbench HTTP, calibration, follow-up and offline download checked")


if __name__ == "__main__":
    exercise()
