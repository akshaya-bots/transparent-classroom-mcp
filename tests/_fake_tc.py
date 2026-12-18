"""A local fake Transparent Classroom server that records every request."""

from __future__ import annotations

import json
import threading
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class Recorded:
    method: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str] = field(default_factory=dict)


class FakeTC:
    def __init__(self) -> None:
        self.requests: list[Recorded] = []
        self.routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.total_items = 3
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                parts = urllib.parse.urlsplit(self.path)
                query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
                fake.requests.append(
                    Recorded(
                        method=self.command,
                        path=parts.path,
                        query=query,
                        headers={k.lower(): v for k, v in self.headers.items()},
                    )
                )
                status, headers, body = fake.respond(parts.path, query)
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _handle

            def log_message(self, format, *args):  # silence test output
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def respond(self, path: str, query: dict[str, list[str]]) -> tuple[int, dict[str, str], bytes]:
        if path in self.routes:
            return self.routes[path]
        if "page" in query:
            page = int(query["page"][0])
            per_page = int(query.get("per_page", ["50"])[0])
            items = [{"id": i} for i in range(1, self.total_items + 1)]
            data = items[(page - 1) * per_page : page * per_page]
        else:
            data = {"ok": True, "path": path}
        return 200, {"Content-Type": "application/json"}, json.dumps(data).encode()

    def start(self) -> "FakeTC":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
