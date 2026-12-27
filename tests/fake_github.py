"""A small GitHub stand-in on localhost, so tests use the real HTTP code."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PAGE_SIZE = 2


class FakeGitHub:
    def __init__(self, followers=(), following=(), organizations=()):
        self.lists = {"followers": list(followers), "following": list(following)}
        self.organizations = set(organizations)
        self.scopes = "user:follow"
        self.changes = []  # Every PUT and DELETE received, such as ("PUT", "alice").
        self.replies = {}  # (method, path) -> (status, headers, body), to force a reply.
        self.ignored = set()  # Changes to these are accepted but do nothing.
        self.tokens = set()

        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                fake._handle(self)

            do_PUT = do_DELETE = do_GET

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()

    def _handle(self, request):
        self.tokens.add(request.headers.get("Authorization"))
        parsed = urlparse(request.path)
        path, method = parsed.path, request.command
        page = int(parse_qs(parsed.query).get("page", ["1"])[0])
        name = path.rsplit("/", 1)[-1]
        if method != "GET":
            self.changes.append((method, name))

        forced = self.replies.get((method, path if page == 1 else f"{path}?page={page}"))
        if forced:
            return self._send(request, *forced)
        if path == "/user":
            return self._send(request, 200, {"X-OAuth-Scopes": self.scopes}, self._account("me"))
        if method == "GET":
            names = self.lists[name]
            headers = {}
            if len(names) > page * PAGE_SIZE:
                headers["Link"] = f'<{self.url}{path}?per_page=100&page={page + 1}>; rel="next"'
            start = (page - 1) * PAGE_SIZE
            body = [self._account(item) for item in names[start : start + PAGE_SIZE]]
            return self._send(request, 200, headers, body)

        following = self.lists["following"]
        if name not in self.ignored:
            if method == "PUT":
                following.append(name)
            else:
                following.remove(name)
        self._send(request, 204, {}, None)

    def _account(self, name):
        kind = "Organization" if name in self.organizations else "User"
        return {"login": name, "html_url": f"https://github.com/{name}", "type": kind}

    @staticmethod
    def _send(request, status, headers, body):
        content = b"" if body is None else json.dumps(body).encode()
        request.send_response(status)
        for key, value in headers.items():
            request.send_header(key, value)
        if status != 204:
            request.send_header("Content-Length", str(len(content)))
        request.end_headers()
        request.wfile.write(content)
