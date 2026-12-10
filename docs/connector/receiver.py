#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A minimal receiver for a NodeScale gateway's outbound connector, standard library only.

Accepts the gateway's POSTs and prints each event as one JSON line, with the gateway's id:

    CONNECTOR_TOKEN=<token> python3 receiver.py --port 8443 --cert cert.pem --key key.pem

Without ``--cert`` it serves plain HTTP, which a gateway sends to only when it runs with
``CONNECTOR_ALLOW_HTTP=true``. It keeps the last ``seq`` per gateway in memory and skips an
event at or below it, which the gateway resends when it restarts before reading a reply.
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import ssl
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, TextIO

SCHEMA = "nodescale.connector/1"
MAX_BODY = 16 * 1024 * 1024


def handler(token: str, out: TextIO) -> type[BaseHTTPRequestHandler]:
    last_seq: dict[str, int] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {token}".encode()):
                self.reply(401)
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self.reply(413)
                return
            try:
                batch: dict[str, Any] = json.loads(self.rfile.read(length))
                gateway = batch["gateway"]["id"]
                events = batch["events"]
            except (ValueError, KeyError, TypeError):
                self.reply(400)
                return
            if batch.get("schema") != SCHEMA:
                self.reply(422)
                return
            for event in events:
                if event["seq"] > last_seq.get(gateway, 0):
                    last_seq[gateway] = event["seq"]
                    print(json.dumps({"gateway": gateway, **event}), file=out, flush=True)
            self.reply(200)

        def reply(self, status: int) -> None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="0.0.0.0")  # noqa: S104 -- a receiver listens for gateways
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert", help="serve HTTPS with this certificate chain (PEM)")
    parser.add_argument("--key", help="the certificate's private key (PEM)")
    args = parser.parse_args()
    token = os.environ.get("CONNECTOR_TOKEN", "")
    if not token:
        sys.exit("set CONNECTOR_TOKEN to the token the gateway sends")
    server = HTTPServer((args.host, args.port), handler(token, sys.stdout))
    if args.cert:
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.load_cert_chain(args.cert, args.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
