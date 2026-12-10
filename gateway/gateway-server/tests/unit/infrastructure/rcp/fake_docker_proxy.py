# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A stand-in docker-socket proxy on 127.0.0.1 that answers as Docker does.

The adapters that drive the wsbrd container speak HTTP to the docker-socket
proxy. Mocking the HTTP client would test them against our idea of Docker;
this server encodes Docker's own rules instead, the ones the adapters get
wrong if they get anything wrong (moby ``daemon/start.go``, ``daemon/stop.go``,
``container/state.go``, ``container/container.go``):

- ``POST /containers/{id}/stop`` on a container that is not running answers
  **304**, not 204; so does ``/start`` on one that is.
- A container in a restart loop has ``State.Status`` ``restarting`` while
  ``State.Running`` stays **true** -- so ``start`` answers 304 on it, and a
  reader that checks ``Running`` first calls it healthy.
- A start or restart through the API resets ``RestartCount`` to 0, and a
  restart-policy restart after a crash adds one.
- ``/restart`` stops a running container (restarting counts as running) and
  then starts it, in one call; on a stopped one it just starts it.
- ``GET /containers/json`` gives each container's ``State`` as the status
  string, and its ``name`` filter matches any name containing the given one.

Every request's method and path is kept in ``requests``, so a test can show
which calls an adapter makes.

``start_outcome`` says what the next start does: ``runs`` stays up,
``crash_loop`` dies at once and Docker's ``unless-stopped`` policy keeps
restarting it, ``exits`` dies and stays down.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Literal, Optional
from urllib.parse import parse_qs, urlsplit

StartOutcome = Literal["runs", "crash_loop", "exits"]

_RUNNING_STATUSES = frozenset({"running", "restarting", "paused"})


@dataclass
class FakeContainer:
    """The one container the proxy knows, with Docker's state fields."""

    name: str = "wsbrd"
    id: str = "4f3c2b1a0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b"
    status: str = "running"
    restart_count: int = 0
    exit_code: int = 0
    starts: int = 0
    start_outcome: StartOutcome = "runs"
    calls: list[str] = field(default_factory=list)

    @property
    def running(self) -> bool:
        """Docker's State.Running: true while running, paused or restarting."""
        return self.status in _RUNNING_STATUSES

    @property
    def started_at(self) -> str:
        """State.StartedAt, moving on with every start."""
        return f"2026-10-07T09:00:{self.starts:02d}.000000000Z"

    def inspect_body(self) -> dict[str, Any]:
        """GET /containers/{id}/json, the parts the adapters read."""
        return {
            "Id": self.id,
            "Name": f"/{self.name}",
            "RestartCount": self.restart_count,
            "State": {
                "Status": self.status,
                "Running": self.running,
                "Paused": self.status == "paused",
                "Restarting": self.status == "restarting",
                "Dead": self.status == "dead",
                "ExitCode": self.exit_code,
                "StartedAt": self.started_at,
                "FinishedAt": "0001-01-01T00:00:00Z",
            },
        }

    def stop(self) -> None:
        self.status = "exited"
        self.exit_code = 0

    def start(self) -> None:
        # An API start resets the count of restart-policy restarts.
        self.restart_count = 0
        self.starts += 1
        if self.start_outcome == "runs":
            self.status = "running"
            self.exit_code = 0
        elif self.start_outcome == "crash_loop":
            # Died within a second; unless-stopped is restarting it.
            self.status = "restarting"
            self.exit_code = 1
            self.restart_count = 1
        else:
            self.status = "exited"
            self.exit_code = 1


class FakeDockerProxy:
    """A threaded HTTP server playing the docker-socket proxy for one container."""

    def __init__(self, container: Optional[FakeContainer] = None) -> None:
        self.container = container
        self.requests: list[tuple[str, str]] = []
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler_class())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host!s}:{port}"

    def __enter__(self) -> FakeDockerProxy:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    def _find(self, ref: str) -> Optional[FakeContainer]:
        c = self.container
        if c is not None and ref in {c.name, c.id}:
            return c
        return None

    def answer_get(self, path: str) -> tuple[int, Any]:
        """Docker's reply to a GET: (status, JSON body or None)."""
        url = urlsplit(path)
        parts = url.path.strip("/").split("/")
        if parts == ["containers", "json"]:
            names = json.loads(parse_qs(url.query).get("filters", ["{}"])[0]).get("name", [])
            c = self.container
            if c is None or (names and not any(re.search(n, c.name) for n in names)):
                return 200, []
            return 200, [{"Id": c.id, "Names": [f"/{c.name}"], "State": c.status}]
        if len(parts) == 3 and parts[0] == "containers" and parts[2] == "json":
            found = self._find(parts[1])
            if found is None:
                return 404, {"message": f"No such container: {parts[1]}"}
            return 200, found.inspect_body()
        return 404, {"message": "page not found"}

    def answer_post(self, path: str) -> tuple[int, Any]:
        """Docker's reply to a POST: 204 done, 304 already so, 404 unknown."""
        parts = urlsplit(path).path.strip("/").split("/")
        if len(parts) != 3 or parts[0] != "containers" or parts[2] not in {"stop", "start", "restart"}:
            return 404, {"message": "page not found"}
        c = self._find(parts[1])
        if c is None:
            return 404, {"message": f"No such container: {parts[1]}"}
        action = parts[2]
        c.calls.append(action)
        if action == "stop":
            if not c.running:
                return 304, None
            c.stop()
        elif action == "start":
            if c.running:
                return 304, None
            c.start()
        else:
            if c.running:
                c.stop()
            c.start()
        return 204, None

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                del format, args

            def _reply(self, answer: tuple[int, Any]) -> None:
                status, body = answer
                payload = b"" if body is None else json.dumps(body).encode()
                self.send_response(status)
                if payload:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if payload:
                    self.wfile.write(payload)

            def do_GET(self) -> None:  # noqa: N802 -- http.server's dispatch name
                proxy.requests.append(("GET", self.path))
                self._reply(proxy.answer_get(self.path))

            def do_POST(self) -> None:  # noqa: N802 -- http.server's dispatch name
                proxy.requests.append(("POST", self.path))
                self._reply(proxy.answer_post(self.path))

        return Handler
