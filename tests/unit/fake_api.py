# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

TOKEN = "cak_test_secret_token_value"


def problem(slug, status, detail="", title="Problem", **extra):
    body = {"type": "https://api.cloudafrica.net/problems/" + slug, "title": title, "status": status, "detail": detail}
    body.update(extra)
    return status, {"Content-Type": "application/problem+json"}, body


def ok(body, status=200, headers=None):
    return status, dict(headers or {}), body


class FakeApi:
    """A real local HTTP server that answers from a script, so the stdlib transport is exercised."""

    def __init__(self):
        self.requests = []
        self._script = {}
        self._lock = threading.Lock()
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _serve(self):
                parts = urlsplit(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                sent = self.rfile.read(length) if length else b""
                with api._lock:
                    api.requests.append(
                        {
                            "method": self.command,
                            "path": parts.path,
                            "query": {k: v[0] for k, v in parse_qs(parts.query).items()},
                            "query_all": parse_qs(parts.query),
                            "headers": {k.lower(): v for k, v in self.headers.items()},
                            "body": sent,
                        }
                    )
                    queue = api._script.get((self.command, parts.path))
                    reply = queue.pop(0) if queue else problem("unscripted", 599, "no scripted reply")
                status, headers, body = reply
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST = do_PUT = do_DELETE = _serve

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.endpoint = "http://127.0.0.1:%d" % self._server.server_address[1]
        self._thread = threading.Thread(target=lambda: self._server.serve_forever(poll_interval=0.01), daemon=True)
        self._thread.start()

    def on(self, method, path, *replies):
        with self._lock:
            self._script.setdefault((method, path), []).extend(replies)

    def seen(self, method=None, path=None):
        return [r for r in self.requests if (method is None or r["method"] == method) and (path is None or r["path"] == path)]

    def close(self):
        self._server.shutdown()
        self._server.server_close()


def vm(vm_id="vm-1", name="web-1", status="running", **fields):
    body = {
        "id": vm_id,
        "name": name,
        "slug": name.lower().replace(" ", "-"),
        "status": status,
        "cpu": {"cores": 2},
        "memory": {"totalMb": 2048},
        "disk": {"sizeGb": 40},
        "privateIp": "10.0.0.%d" % (abs(hash(vm_id)) % 200 + 1),
        "publicIp": None,
        "image": "ubuntu-24.04",
        "datacenter": "jnb1",
        "vpcName": "prod net",
        "vpcId": "vpc-1",
        "createdAt": "2026-01-01T00:00:00Z",
    }
    body.update(fields)
    return body
