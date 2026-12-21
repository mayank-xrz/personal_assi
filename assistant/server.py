"""Tiny loopback-only dashboard server. Handles one user's requests in order."""

import asyncio
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .agents.calendar import due_reminders

WEB = Path(__file__).with_name("web")
ASSETS = {
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def _local_request(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        return (
            host in {f"127.0.0.1:{port}", f"localhost:{port}"}
            and self.headers.get("Origin") in (None, f"http://{host}")
            and self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin")
        )

    def _reply(self, payload, status=200, content_type="application/json"):
        if content_type == "application/json":
            payload = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if not self._local_request():
            return self._reply({"error": "Local dashboard only."}, 403)
        if self.path == "/api/state":
            return self._reply(self.server.bot.state())
        if self.path in ASSETS:
            name, content_type = ASSETS[self.path]
            return self._reply((WEB / name).read_bytes(), content_type=content_type)
        self._reply({"error": "Unknown page."}, 404)

    def do_POST(self):
        if not self._local_request():
            return self._reply({"error": "Local dashboard only."}, 403)
        if self.headers.get_content_type() != "application/json":
            return self._reply({"error": "Expected a JSON request."}, 415)
        bot = self.server.bot
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/ask" and set(data) == {"message"}:
                result = asyncio.run(bot.ask(data["message"]))
            elif self.path == "/api/approve" and set(data) == {"token", "approved"}:
                result = asyncio.run(bot.approve(data["token"], data["approved"]))
            elif self.path == "/api/reminders" and not data:
                result = {"reminders": due_reminders(bot.store)}
            else:
                raise ValueError("Invalid action or parameters.")
        except (ValueError, RecursionError) as exc:
            return self._reply({"error": str(exc)}, 400)
        except sqlite3.Error:
            return self._reply({"error": "Could not access local storage."}, 503)
        self._reply(result)


def serve(bot, port):
    with HTTPServer(("127.0.0.1", port), Handler) as server:
        server.bot = bot
        print(f"Open http://127.0.0.1:{server.server_port}/ · Ctrl+C to stop", flush=True)
        server.serve_forever()
