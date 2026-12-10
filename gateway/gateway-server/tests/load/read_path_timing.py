#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What one read of each polled aggregate costs a gateway, and one view model in a list.

Standalone script (NOT pytest), the quiet-gateway companion to ``polling_soak.py``.
The soak says whether open tabs hurt the gateway; this says what each read costs,
so a before/after on the same device is a number per route.

Method:

* **Marginal cost.** Every round reads ``/api/health`` first, then each route,
  on one keep-alive connection, and records time to first byte. A route's
  marginal is its TTFB minus the same round's health TTFB. Health does no work,
  so the subtraction removes the network round trip (often larger than the
  costs being measured) and the fixed cost of a request. The route order
  rotates each round, so no route always follows health. Reported as the
  median over rounds.
* **One view model in a list.** Pairs of ``/devices/view-models`` reads,
  ``pageSize=1`` and a page holding the whole fleet, back to back in alternating
  order. The median paired difference divided by (fleet size - 1) is the cost of
  one more view model in a page.
* **Rounds 3 s apart.** A live fleet moves the aggregates' version on most polls
  (RSSI alone changes on about half of them), so most reads land on a memo miss,
  as a dashboard tab's do. Reading faster than the poll would time memo hits.

Take enough rounds that the median holds still to well under a millisecond
between runs; the default, 40, is chosen for that.

Run it against a quiet gateway (no dashboard open), and again after a change::

    uv run python tests/load/read_path_timing.py --base-url http://<gateway>:8080 \\
        --session-cookie session=<value> --output /tmp/read-path-timing.json

``--username``/``--password`` log in instead, as ``polling_soak.py`` does.
``--route NAME=PATH`` (repeatable) adds a route to time, such as a pack's own
fleet aggregate, to the framework's ones below.
Exit code: 0 when every read answered 200, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

log = logging.getLogger("read_path_timing")

ROUTES: dict[str, str] = {
    "dashboard": "/api/v1/monitoring/dashboard",
    "alarm_counts": "/api/v1/alarms/counts",
}
"""The framework's aggregate, plus ``alarm_counts``: a signed-in route with no fleet
work, so its marginal is the floor every ``/api/v1`` read pays on this hardware.
``--route`` adds a pack's own."""

VM_LIST = "/api/v1/devices/view-models"
HEALTH = "/api/health"


def _ttfb_ms(client: httpx.Client, path: str, params: dict[str, int] | None = None) -> float:
    """Milliseconds from sending the request to the response headers; the body is then drained."""
    start = time.perf_counter()
    with client.stream("GET", path, params=params) as resp:
        first_byte = time.perf_counter() - start
        resp.read()
    if resp.status_code != 200:
        raise RuntimeError(f"GET {path} answered {resp.status_code}")
    return first_byte * 1000


def marginals(rows: list[dict[str, float]]) -> dict[str, float]:
    """Median of each route's TTFB minus its round's health TTFB."""
    names = [name for name in rows[0] if name != "health"]
    return {name: statistics.median(row[name] - row["health"] for row in rows) for name in names}


def per_vm_ms(pairs: list[tuple[float, float]], fleet_size: int) -> float | None:
    """Median paired (full page - one VM) difference, per extra view model."""
    if fleet_size < 2:
        return None
    return statistics.median(full - one for one, full in pairs) / (fleet_size - 1)


def _fleet_size(client: httpx.Client) -> int:
    resp = client.get(VM_LIST, params={"page": 1, "pageSize": 1})
    resp.raise_for_status()
    body = resp.json()
    data = body.get("data", body)
    total = data.get("totalCount") if isinstance(data, dict) else None
    if total is None:
        total = (body.get("meta") or {}).get("pagination", {}).get("total")
    return int(total or 0)


def _client(args: argparse.Namespace) -> httpx.Client:
    cookies: dict[str, str] = {}
    if args.session_cookie:
        name, sep, value = args.session_cookie.partition("=")
        if not sep or not name or not value:
            raise SystemExit("--session-cookie takes NAME=VALUE")
        cookies[name] = value
    client = httpx.Client(base_url=args.base_url, timeout=20.0, cookies=cookies)
    if args.username:
        resp = client.post("/api/v1/auth/login", json={"username": args.username, "password": args.password})
        resp.raise_for_status()
    return client


def run(args: argparse.Namespace) -> dict[str, object]:
    with _client(args) as client:
        fleet = _fleet_size(client)
        page = max(1, fleet)
        routes = list({**args.extra_routes, **ROUTES}.items())
        rows: list[dict[str, float]] = []
        pairs: list[tuple[float, float]] = []
        for i in range(args.rounds):
            row = {"health": _ttfb_ms(client, HEALTH)}
            rotated = routes[i % len(routes) :] + routes[: i % len(routes)]
            for name, path in rotated:
                row[name] = _ttfb_ms(client, path)
            rows.append(row)
            sizes = (1, page) if i % 2 == 0 else (page, 1)
            got = {size: _ttfb_ms(client, VM_LIST, {"page": 1, "pageSize": size}) for size in sizes}
            pairs.append((got[1], got[page]))
            time.sleep(args.spacing)
    return {
        "startedAt": args.started_at,
        "baseUrl": args.base_url,
        "rounds": args.rounds,
        "spacingS": args.spacing,
        "fleetSize": fleet,
        "healthTtfbP50Ms": round(statistics.median(r["health"] for r in rows), 2),
        "marginalP50Ms": {k: round(v, 2) for k, v in marginals(rows).items()},
        "perViewModelMs": None if (v := per_vm_ms(pairs, fleet)) is None else round(v, 3),
        "rows": rows,
        "vmPairs": pairs,
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description="Per-read cost of the polled aggregates")
    parser.add_argument("--base-url", required=True, help="Gateway origin, no trailing slash")
    parser.add_argument("--rounds", type=int, default=40, help="Rounds (enough for a stable median)")
    parser.add_argument("--spacing", type=float, default=3.0, help="Seconds between rounds")
    parser.add_argument("--username", help="Log in as this user (gateways with auth on)")
    parser.add_argument("--password", help="Password for --username")
    parser.add_argument("--session-cookie", help="NAME=VALUE of a session opened elsewhere, instead of logging in")
    parser.add_argument("--output", help="Write the full report (every round) as JSON here")
    parser.add_argument(
        "--route",
        action="append",
        default=[],
        metavar="NAME=PATH",
        help="Also time this route (repeatable), e.g. a pack's fleet aggregate",
    )
    args = parser.parse_args()
    args.extra_routes = {}
    for spec in args.route:
        name, sep, path = spec.partition("=")
        if not sep or not name or not path.startswith("/"):
            parser.error(f"--route takes NAME=/path, got {spec!r}")
        args.extra_routes[name] = path
    args.started_at = datetime.now(UTC).isoformat()
    try:
        report = run(args)
    except (RuntimeError, httpx.HTTPError):
        log.exception("read failed")
        return 1
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=1))
    summary = {k: v for k, v in report.items() if k not in ("rows", "vmPairs")}
    log.info("%s", json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
