# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Stand-in for the gateway's services in the updater's real-Docker test lane.

One image plays every role, chosen by argv[1]; its version is baked in at build time
(STANDIN_VERSION, STANDIN_HEAD, STANDIN_BAD).

  gateway-server  HTTP on 8080: /api/health. On start it opens the SQLite database as the real
                  server does (WAL mode, alembic_version) and "migrates" the head forward,
                  never back. A bad build (STANDIN_BAD=1) moves the head to h9, drops the
                  `marker` table and never reports healthy, so a rollback has to restore the
                  database.
  tftpd-hpa       sleeps, ignoring SIGTERM, so a stop takes the whole stop_grace_period: the
                  window a kill mid-recreate needs.
  anything else   sleeps; exits on SIGTERM.

It writes nothing inside the container outside /data (a volume).
"""

import json
import os
import signal
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

ROLE = sys.argv[1] if len(sys.argv) > 1 else "idle"
VERSION = os.environ.get("STANDIN_VERSION", "v0")
HEAD = os.environ.get("STANDIN_HEAD", "h1")
BAD = os.environ.get("STANDIN_BAD") == "1"
DB = "/data/iot_gateway.db"


def migrate() -> sqlite3.Connection:
    # Returned still open: the real server holds one for its whole life, so the -wal and -shm
    # files exist whenever the updater reads.
    conn = sqlite3.connect(DB, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE IF NOT EXISTS alembic_version (version_num TEXT NOT NULL)")
    row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    target = "h9" if BAD else HEAD
    if row is None:
        conn.execute("INSERT INTO alembic_version VALUES (?)", (target,))
    elif target > row[0]:
        conn.execute("UPDATE alembic_version SET version_num = ?", (target,))
    if BAD:
        conn.execute("DROP TABLE IF EXISTS marker")
    conn.commit()
    return conn


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        if self.path.split("?", 1)[0] == "/api/health":
            code, doc = (500, {"status": "bad"}) if BAD else (200, {"status": "ok", "version": VERSION})
        else:
            code, doc = 404, {"error": "not found"}
        body = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


def main() -> None:
    if ROLE == "tftpd-hpa":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    else:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"standin {ROLE} {VERSION} starting", flush=True)
    if ROLE == "gateway-server":
        conn = migrate()  # noqa: F841 (held open for the process's life)
        HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
