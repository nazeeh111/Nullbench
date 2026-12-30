"""Optional same-origin loopback UI. No requested paths, storage or instrument API.

The solver is also callable directly. The static viewer and normal command line
do not import this module and make no HTTP requests.
"""

from __future__ import annotations

import base64
import csv
import io
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

from nullbench.model import canonical, decode, require
from nullbench.storage import put
from tools.next_probe import context
from tools.trace_delivery import render_members, solve
from tools.trace_io import append, assemble, parse_csv
from tools.trace_lab import calibration, preview, view

MAX_BODY = 262144


def resolve(payload):
    require(
        type(payload) is dict
        and all(type(v) is str and len(v) <= MAX_BODY for v in payload.values()),
        "expected local text input",
    )
    if set(payload) == {"trace", "radius"}:
        data = decode(payload["trace"])
        context(data)
        return calibration(data, float(payload["radius"]))
    if set(payload) == {"deck", "csv"}:
        data = assemble(payload["deck"], payload["csv"])
    elif set(payload) in ({"trace"}, {"trace", "more"}):
        data = decode(payload["trace"])
        context(data)
        if "more" in payload:
            require(len(payload["more"]) <= 64000, "oversized update")
            earlier = solve(data)
            data = append(data, earlier["proof.json"], parse_csv(payload["more"]))
    else:
        raise ValueError("expected a passive deck and CSV, or an inverse trace")
    files = solve(data)
    response = preview(files)
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w") as z:
        for name, body in render_members(files, view(files)).items():
            put(z, name, body)
    return dict(board=response, archive=base64.b64encode(memory.getvalue()).decode("ascii"))


class Local(BaseHTTPRequestHandler):
    server_version = "Nullbench"
    sys_version = ""
    timeout = 15

    def log_message(self, *args):
        pass

    def reply(self, code, content, mime="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(content)
        self.close_connection = True

    def local(self):
        return self.client_address[0] == "127.0.0.1" and self.headers.get_all("Host") == [
            self.server.authority
        ]

    def do_GET(self):
        if self.local() and self.path == "/":
            self.reply(200, self.server.html, "text/html")
        else:
            self.reply(404, b"Only the local workbench is available.")

    def do_POST(self):
        allowed = (
            self.local()
            and self.path == "/solve"
            and self.headers.get_all("Origin") == ["http://" + self.server.authority]
            and self.headers.get_all("X-Nullbench") == ["trace"]
            and self.headers.get_all("Content-Type") == ["application/json"]
            and "Transfer-Encoding" not in self.headers
            and "Content-Encoding" not in self.headers
        )
        if not allowed:
            self.reply(403, b"Use the local workbench.")
            return
        sizes = self.headers.get_all("Content-Length", [])
        if (
            len(sizes) != 1
            or not sizes[0].isascii()
            or not sizes[0].isdecimal()
            or len(sizes[0]) > 6
            or not 1 <= int(sizes[0]) <= MAX_BODY
        ):
            self.reply(413, b"Expected a request of 1 to 262144 bytes.")
            return
        raw = self.rfile.read(int(sizes[0]))
        try:
            require(len(raw) == int(sizes[0]), "incomplete local request")
            out = resolve(decode(raw.decode("utf-8")))
            self.reply(200, canonical(out).encode(), "application/json")
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            IndexError,
            ArithmeticError,
            csv.Error,
            RecursionError,
        ) as exc:
            self.reply(422, canonical(dict(error=str(exc)[:300])).encode(), "application/json")


def serve():
    page = view(live=True).encode()
    with HTTPServer(("127.0.0.1", 0), Local) as server:
        server.authority = f"127.0.0.1:{server.server_port}"
        server.html = page
        print(
            "Open http://" + server.authority + "/ for the local solver. Press Ctrl+C to stop.",
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
