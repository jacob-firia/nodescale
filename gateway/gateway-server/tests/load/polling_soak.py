#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Polling soak-test driver: what open dashboard tabs cost a gateway.

Standalone script (NOT pytest). gateway-web reads every fact by polling, so the
load a gateway carries is set by how many tabs are open and what each one
fetches. This driver replays that load: each simulated tab polls the endpoints
the overview (or the alarm page) polls, at the cadences gateway-web
uses, while three probes watch the gateway. The endpoints and cadences come
from the gateway's hot-route lists: the core's (``src/api/hot_routes.json``)
and, given with ``--manifest``, those of the packs the gateway composes. A web
app's polled-route check keeps them in step with what the screens actually
poll, so the load this driver replays cannot drift from them.

* **Event-loop delay.** ``GET /api/health`` every 250 ms. The handler does no
  work, so its latency is time spent waiting behind other work on the single
  asyncio loop -- the same loop that drives the CoAP poller. A rising p95 here
  means mesh polls are being delayed.
* **Mesh poll period.** ``GET /api/v1/gateway/poll-schedule`` every 10 s,
  recording ``measuredPeriodSec``. If serving tabs starves the poller, the
  measured period stretches.
* **Process CPU** (optional, ``--server-pid``): gateway-server's CPU share,
  children included, sampled every 5 s. On a real gateway, record
  ``docker stats gateway-server`` alongside instead.

A baseline window with no tabs runs first, so every probe can be compared with
and without load. Run it against a mock gateway with a large fleet::

    curl -X POST localhost:$API/api/v1/dev/mocknet/scenarios/demo_scale/start
    uv run python tests/load/polling_soak.py --base-url http://localhost:$API \\
        --clients 6 --baseline-min 2 --duration-min 10 --output-dir /tmp/soak

A gateway whose packs poll routes of their own gives each pack's list with
``--manifest <pack>/hot_routes.json``, once per pack.

Against a gateway with authentication on, pass ``--username``/``--password``;
the driver logs in once per tab, as a browser would. A gateway reached with a
session that was opened elsewhere (one redeemed from a cloud-signed assertion,
for example) takes ``--session-cookie NAME=VALUE`` instead; every tab sends it. ``--gzip`` sends
``Accept-Encoding: gzip`` so payload sizes reflect what crosses the wire when
the reverse proxy compresses.

Numbers taken on a development machine are relative only, since it can be many
times faster than a gateway; absolute limits come from a run on gateway hardware.

Exit code: 0 when the run completed with under 1% failed requests, 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import psutil

if TYPE_CHECKING:
    from collections.abc import Sequence

log = logging.getLogger("polling_soak")

HEALTH_PROBE_INTERVAL_S = 0.25
POLL_SCHEDULE_PROBE_INTERVAL_S = 10.0
CPU_SAMPLE_INTERVAL_S = 5.0
STALL_THRESHOLD_MS = 100.0
VIEW_MODEL_PAGE_SIZE = 200
MAX_ERROR_RATE = 0.01


#: The screen profiles a hot route may name in ``soakProfiles``.
SOAK_PROFILES = ("overview", "alarms")


@dataclass(frozen=True)
class PolledEndpoint:
    name: str
    path: str
    interval_s: float
    paged: bool = False


# Located by position, not imported: this script runs as a file, so ``src`` is
# not on its import path.
HOT_ROUTES_PATH = Path(__file__).resolve().parents[2] / "src" / "api" / "hot_routes.json"


def load_profiles(paths: Sequence[Path] = (HOT_ROUTES_PATH,)) -> dict[str, tuple[PolledEndpoint, ...]]:
    """Each screen profile's polls, from the hot-route lists ``paths``.

    A route joins every profile named in its ``soakProfiles``, polled at its
    ``cadenceS`` with the query string a screen sends. A paged route walks
    every page per poll, as gateway-web does, so its query is the page walk's.
    """
    profiles: dict[str, list[PolledEndpoint]] = {}
    for route in (route for path in paths for route in json.loads(path.read_text())["routes"]):
        if not route.get("soakProfiles"):
            continue
        if route.get("cadenceS") is None:
            msg = f"{route['path']} is in a soak profile but declares no cadenceS"
            raise ValueError(msg)
        paged = bool(route.get("soakPaged", False))
        query = route.get("query")
        url = route["path"] if paged or not query else f"{route['path']}?{query}"
        name = route["path"].removeprefix("/api/v1/").replace("/", "-")
        for profile in route["soakProfiles"]:
            profiles.setdefault(profile, []).append(PolledEndpoint(name, url, float(route["cadenceS"]), paged))
    return {profile: tuple(endpoints) for profile, endpoints in profiles.items()}


@dataclass
class EndpointStats:
    latencies_ms: list[float] = field(default_factory=list)
    bytes: list[int] = field(default_factory=list)
    errors: int = 0
    # GETs re-sent once after the server closed an idle keep-alive connection
    # just as the request went out (see `_get`). Not errors: a browser and
    # Caddy re-send these too.
    retries: int = 0


def _percentiles(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"n": 0, "p50": None, "p95": None, "p99": None, "max": None}
    ordered = sorted(values)

    def pick(q: float) -> float:
        return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 2)

    return {"n": len(ordered), "p50": pick(0.50), "p95": pick(0.95), "p99": pick(0.99), "max": round(ordered[-1], 2)}


class Probes:
    """The three gateway-side probes, recorded per window (baseline, load)."""

    def __init__(self, base_url: str, headers: dict[str, str], server_pid: int | None) -> None:
        self._base_url = base_url
        self._headers = headers
        self._server_pid = server_pid
        self.health_ms: dict[str, list[float]] = {"baseline": [], "load": []}
        self.poll_period_s: dict[str, list[float]] = {"baseline": [], "load": []}
        self.cpu_pct: dict[str, list[float]] = {"baseline": [], "load": []}
        self.window = "baseline"

    async def run(self, client: httpx.AsyncClient, stop: asyncio.Event) -> None:
        await asyncio.gather(self._health(client, stop), self._poll_period(client, stop), self._cpu(stop))

    async def _health(self, client: httpx.AsyncClient, stop: asyncio.Event) -> None:
        while not stop.is_set():
            started = time.perf_counter()
            try:
                await client.get(f"{self._base_url}/api/health")
                self.health_ms[self.window].append((time.perf_counter() - started) * 1000)
            except httpx.HTTPError as exc:
                log.warning("health probe failed: %s", exc)
            await _sleep_or_stop(stop, HEALTH_PROBE_INTERVAL_S)

    async def _poll_period(self, client: httpx.AsyncClient, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                resp = await client.get(f"{self._base_url}/api/v1/gateway/poll-schedule", headers=self._headers)
                period = resp.json().get("data", {}).get("measuredPeriodSec")
                if isinstance(period, int | float):
                    self.poll_period_s[self.window].append(float(period))
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("poll-schedule probe failed: %s", exc)
            await _sleep_or_stop(stop, POLL_SCHEDULE_PROBE_INTERVAL_S)

    async def _cpu(self, stop: asyncio.Event) -> None:
        if self._server_pid is None:
            return
        root = psutil.Process(self._server_pid)
        tracked: dict[int, psutil.Process] = {}
        while not stop.is_set():
            # cpu_percent() compares with the previous call on the same Process
            # object, so the objects are kept across samples.
            procs = [root, *root.children(recursive=True)]
            total = 0.0
            for proc in procs:
                kept = tracked.setdefault(proc.pid, proc)
                try:
                    total += kept.cpu_percent(None)
                except psutil.Error:
                    tracked.pop(proc.pid, None)
            if total > 0:
                self.cpu_pct[self.window].append(total)
            await _sleep_or_stop(stop, CPU_SAMPLE_INTERVAL_S)


async def _sleep_or_stop(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=seconds)


async def _login(client: httpx.AsyncClient, base_url: str, username: str, password: str) -> None:
    resp = await client.post(f"{base_url}/api/v1/auth/login", json={"username": username, "password": password})
    resp.raise_for_status()


def _session_cookies(args: argparse.Namespace) -> dict[str, str]:
    """The ``--session-cookie NAME=VALUE`` pair as a cookie dict, or none."""
    if not args.session_cookie:
        return {}
    name, sep, value = args.session_cookie.partition("=")
    if not sep or not name or not value:
        raise SystemExit("--session-cookie takes NAME=VALUE")
    return {name: value}


async def _get(
    client: httpx.AsyncClient, url: str, stats: EndpointStats, params: dict[str, int] | None = None
) -> httpx.Response:
    """GET, re-sent once if a reused connection was closed under it.

    uvicorn closes an idle keep-alive connection after 5 s. A poller on a 5 s
    clock whose responses take a few milliseconds reuses its connection at
    almost exactly that age, and now and then the server closes it as the
    request leaves: the read fails with an empty `ReadError`. Browsers and
    Caddy (Go's transport) re-send an idempotent request in that case, so the
    driver does too and counts it, instead of reporting a failure no real
    client would see.
    """
    try:
        return await client.get(url, params=params)
    except (httpx.ReadError, httpx.RemoteProtocolError):
        stats.retries += 1
        return await client.get(url, params=params)


async def _fetch(client: httpx.AsyncClient, base_url: str, endpoint: PolledEndpoint, stats: EndpointStats) -> int:
    """One poll of one endpoint, as gateway-web makes it. Returns bytes received."""
    if not endpoint.paged:
        resp = await _get(client, f"{base_url}{endpoint.path}", stats)
        resp.raise_for_status()
        return resp.num_bytes_downloaded
    # gateway-web walks every page of the fleet view-model list per poll.
    received, page = 0, 1
    while True:
        resp = await _get(
            client, f"{base_url}{endpoint.path}", stats, params={"page": page, "pageSize": VIEW_MODEL_PAGE_SIZE}
        )
        resp.raise_for_status()
        received += resp.num_bytes_downloaded
        if not resp.json().get("data", {}).get("hasMore"):
            return received
        page += 1


async def _poll_endpoint(
    client: httpx.AsyncClient,
    base_url: str,
    endpoint: PolledEndpoint,
    stats: EndpointStats,
    stop: asyncio.Event,
    offset_s: float,
) -> None:
    await _sleep_or_stop(stop, offset_s)
    while not stop.is_set():
        started = time.perf_counter()
        try:
            # Bytes as received on the wire: compressed when --gzip is set and
            # the reverse proxy compresses.
            stats.bytes.append(await _fetch(client, base_url, endpoint, stats))
            stats.latencies_ms.append((time.perf_counter() - started) * 1000)
        except (httpx.HTTPError, ValueError) as exc:
            stats.errors += 1
            log.warning("%s failed: %r", endpoint.name, exc)
        elapsed = time.perf_counter() - started
        await _sleep_or_stop(stop, max(0.0, endpoint.interval_s - elapsed))


async def _run_tab(
    tab: int,
    args: argparse.Namespace,
    endpoints: tuple[PolledEndpoint, ...],
    stats: dict[str, EndpointStats],
    stop: asyncio.Event,
) -> None:
    headers = {"Accept-Encoding": "gzip"} if args.gzip else {"Accept-Encoding": "identity"}
    async with httpx.AsyncClient(timeout=30.0, headers=headers, cookies=_session_cookies(args)) as client:
        if args.username:
            await _login(client, args.base_url, args.username, args.password)
        # Tabs are opened at different moments, so their clocks do not line up.
        stagger = (tab / max(1, args.clients)) * 5.0
        await asyncio.gather(
            *(
                _poll_endpoint(client, args.base_url, ep, stats[ep.name], stop, stagger + i * 0.1)
                for i, ep in enumerate(endpoints)
            )
        )


def _summarise(
    args: argparse.Namespace, endpoints: tuple[PolledEndpoint, ...], stats: dict[str, EndpointStats], probes: Probes
) -> dict[str, Any]:
    load_s = args.duration_min * 60
    requests = sum(len(s.latencies_ms) + s.errors for s in stats.values())
    errors = sum(s.errors for s in stats.values())
    retries = sum(s.retries for s in stats.values())
    endpoint_rows = {}
    for ep in endpoints:
        s = stats[ep.name]
        endpoint_rows[ep.name] = {
            "intervalS": ep.interval_s,
            "latencyMs": _percentiles(s.latencies_ms),
            "bytesMedian": int(statistics.median(s.bytes)) if s.bytes else None,
            "errors": s.errors,
            "retries": s.retries,
        }
    windows = {}
    for window in ("baseline", "load"):
        health = probes.health_ms[window]
        windows[window] = {
            "eventLoopDelayMs": _percentiles(health),
            "stallsOver100Ms": sum(1 for v in health if v > STALL_THRESHOLD_MS),
            "meshPollPeriodS": _percentiles(probes.poll_period_s[window]),
            "serverCpuPct": _percentiles(probes.cpu_pct[window]),
        }
    return {
        "startedAt": args.started_at,
        "baseUrl": args.base_url,
        "profile": args.profile,
        "clients": args.clients,
        "gzip": args.gzip,
        "baselineMin": args.baseline_min,
        "durationMin": args.duration_min,
        "requests": requests,
        "requestsPerSecond": round(requests / load_s, 2) if load_s else None,
        "errors": errors,
        "retries": retries,
        "endpoints": endpoint_rows,
        "windows": windows,
    }


def _format_summary(report: dict[str, Any]) -> str:
    lines = [
        f"{report['clients']} tabs, profile {report['profile']}, {report['requestsPerSecond']} req/s, "
        f"{report['retries']} re-sent after a closed keep-alive",
        f"{'endpoint':<24}{'p50 ms':>9}{'p95 ms':>9}{'max ms':>9}{'bytes':>11}{'errors':>8}",
    ]
    for name, row in report["endpoints"].items():
        lat = row["latencyMs"]
        lines.append(
            f"{name:<24}{lat['p50']!s:>9}{lat['p95']!s:>9}{lat['max']!s:>9}{row['bytesMedian']!s:>11}{row['errors']:>8}"
        )
    lines.append(f"{'probe':<28}{'baseline p95':>14}{'load p95':>12}{'load max':>12}")
    base, load = report["windows"]["baseline"], report["windows"]["load"]
    for key, label in (
        ("eventLoopDelayMs", "event-loop delay (ms)"),
        ("meshPollPeriodS", "mesh poll period (s)"),
        ("serverCpuPct", "server CPU (%)"),
    ):
        lines.append(f"{label:<28}{base[key]['p95']!s:>14}{load[key]['p95']!s:>12}{load[key]['max']!s:>12}")
    lines.append(f"{'stalls over 100 ms':<28}{base['stallsOver100Ms']!s:>14}{load['stallsOver100Ms']!s:>12}")
    return "\n".join(lines)


async def main(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args.started_at = datetime.now(UTC).isoformat()
    endpoints = load_profiles((HOT_ROUTES_PATH, *args.manifest))[args.profile]
    stats = {ep.name: EndpointStats() for ep in endpoints}

    async with httpx.AsyncClient(timeout=30.0, cookies=_session_cookies(args)) as probe_client:
        if args.username:
            await _login(probe_client, args.base_url, args.username, args.password)
        probes = Probes(args.base_url, {}, args.server_pid)
        probes_stop = asyncio.Event()
        probes_task = asyncio.create_task(probes.run(probe_client, probes_stop))

        log.info("baseline: %.1f min with no tabs", args.baseline_min)
        await asyncio.sleep(args.baseline_min * 60)

        probes.window = "load"
        log.info("load: %d tabs for %.1f min", args.clients, args.duration_min)
        tabs_stop = asyncio.Event()
        tabs = [asyncio.create_task(_run_tab(t, args, endpoints, stats, tabs_stop)) for t in range(args.clients)]
        await asyncio.sleep(args.duration_min * 60)
        tabs_stop.set()
        probes_stop.set()
        await asyncio.gather(*tabs, probes_task)

    report = _summarise(args, endpoints, stats, probes)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"polling-soak-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out_path.write_text(json.dumps(report, indent=2))
    log.info("summary\n%s", _format_summary(report))
    log.info("report written to %s", out_path)

    error_rate = report["errors"] / report["requests"] if report["requests"] else 1.0
    return 0 if error_rate < MAX_ERROR_RATE else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Polling soak-test driver")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Gateway origin, no trailing slash")
    parser.add_argument("--clients", type=int, default=6, help="Simulated open tabs")
    parser.add_argument("--profile", choices=SOAK_PROFILES, default="overview", help="Which page each tab shows")
    parser.add_argument(
        "--manifest",
        type=Path,
        action="append",
        default=[],
        help="A composed pack's hot-route list, polled beside the core's (repeat per pack)",
    )
    parser.add_argument("--baseline-min", type=float, default=2.0, help="Minutes of probes with no tabs first")
    parser.add_argument("--duration-min", type=float, default=10.0, help="Minutes of load")
    parser.add_argument("--gzip", action="store_true", help="Ask for gzip, as a browser does")
    parser.add_argument("--username", help="Log in as this user (gateways with auth on)")
    parser.add_argument("--password", help="Password for --username")
    parser.add_argument(
        "--session-cookie", help="NAME=VALUE of a session opened elsewhere, sent by every tab instead of logging in"
    )
    parser.add_argument("--server-pid", type=int, help="gateway-server PID, to sample its CPU (local runs)")
    parser.add_argument("--output-dir", default="tests/load/reports/", help="Where the JSON report goes")
    sys.exit(asyncio.run(main(parser.parse_args())))
