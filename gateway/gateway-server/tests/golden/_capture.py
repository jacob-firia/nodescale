# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Golden-master capture driver.

Drives a product's act script (the reference application's is ``_acts.py``)
against a ``golden_harness`` and collects the two RAW artifacts the oracle compares (normalization is
``_normalize.py``'s job, downstream):

- **api_corpus** — ``{"<ACT> <METHOD> <path>": {path, status, body}}``.
  Fleet-level GETs are *derived* from the product's OpenAPI snapshot
  (every parameterless GET minus the dev/simulation control plane and the
  SSE stream, plus a few templated fleet GETs at concrete paths), so a new
  endpoint shows up in the next capture as a reviewable diff. Device-scoped
  GETs are template-instantiated per scenario node. The view-model routes
  are ``/api/v1/devices/view-models`` and
  ``/api/v1/devices/{device_id}/view-model``.
- **db_end_state** — SQLAlchemy full-table dump (ALL tables, rows sorted
  by primary key) so a moved handler that silently stops writing rows
  still trips the oracle.

Determinism knobs owned here:

- **Serialized polls** (``serialized_poll``) — one node at a time in
  sorted node-id order via ``gateway.poll_node`` (the targeted path the
  expedited loop uses), never ``poll_all_once``'s ``asyncio.gather``
  fan-out. This includes an act that takes one node offline: gathering the
  live nodes is exactly the interleaving nondeterminism this driver exists
  to kill.
- **Mock-side real-time loop neutralization**
  (``neutralize_realtime_mock_loops``) — a mock node may arm a wall-clock
  timer loop of its own on its first poll (``_sweep_interval_s > 0``,
  ``_auto_task``). That timer is mock-internal, NOT gated by
  ``MESH_AUTO_START_LOOPS``, and would fire at a wall-clock-dependent act,
  so it is disarmed before the first poll.
"""

from __future__ import annotations

import asyncio
import json
import math
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

    import httpx


# Exclusion rules: the dev/simulation control plane (everything under
# /api/v1/dev/; a product adds its own mock-control routes through
# ``corpus_excluded``) and the former SSE stream, gone from the API but still excluded should any capture
# run against an older build.
#
# /api/v1/observability/traffic is excluded too: its entries pass the raw
# transport log through (TrafficLogEntry allows extra fields), which is not
# part of the golden contract.
# /api/v1/observability/event-bus is excluded as pure process-runtime
# telemetry: its body is wall-window rates
# (ratePerSecond, recomputesPerSecond), latency percentiles in real ms, and
# publish/ring counters that include the monotonic-coalesced site and pack VM
# publishes — no field carries a deterministic parity signal. Its SHAPE stays
# covered by the response-shapes snapshot tier.
CORPUS_EXCLUDED_PREFIXES: tuple[str, ...] = ("/api/v1/dev/",)
CORPUS_EXCLUDED_EXACT: frozenset[str] = frozenset(
    {
        "/api/v1/events/stream",
        "/api/v1/observability/traffic",
        "/api/v1/observability/event-bus",
        # Reports measured poll latency in milliseconds, so it cannot replay.
        # Two captures of the same act over the same fleet differ only in
        # latencyP50Ms/latencyP95Ms (4.6 vs 4.5, 4.5 vs 5.7, ...) while every
        # structural field -- node set, rangePolls, rangeSuccessPct, gaps --
        # is identical. Being derived from the snapshot, it entered the corpus
        # on its own and would have made both products' goldens flaky.
        "/api/v1/observability/mesh-trends",
        # Reports the HOST's network interfaces, so it describes the machine
        # running the test rather than anything the gateway did. It cannot be
        # an oracle for two reasons. Across machines the interface names alone
        # differ (a Linux runner has no awdl0), so a laptop capture could never
        # match CI. And on one machine it still moves: macOS rotates the MAC of
        # the Apple Wireless Direct Link interfaces for privacy, which also
        # rewrites the link-local IPv6 derived from it -- measured as awdl0 and
        # llw0 changing MAC between two captures about half an hour apart,
        # while all 29 interfaces and every other field stayed identical.
        "/api/v1/system/network",
    }
)

# Templated fleet GETs the sweep captures at concrete paths. A path with a
# parameter is otherwise skipped, so a fleet read that moves under a
# parameter (the mesh network reads, under the radio) would leave the corpus.
# Each template's concrete paths join the sweep while the snapshot serves the
# template as a GET.
CORPUS_CONCRETE_GETS: dict[str, tuple[str, ...]] = {
    "/api/v1/gateway/meshes/{radio}/network": ("/api/v1/gateway/meshes/subghz/network",),
    "/api/v1/gateway/meshes/{radio}/network/rename": ("/api/v1/gateway/meshes/subghz/network/rename",),
    "/api/v1/gateway/meshes/{radio}/network/rename/devices": ("/api/v1/gateway/meshes/subghz/network/rename/devices",),
}

# The singleton VM route is device-scoped under /devices/.
DEVICE_VIEW_MODEL_TEMPLATE = "/api/v1/devices/{node_id}/view-model"


def derive_fleet_get_paths(openapi_path: Path, *, exclude: frozenset[str] = frozenset()) -> list[str]:
    """Every parameterless GET in the OpenAPI snapshot minus the exclusions above,
    plus the concrete paths of ``CORPUS_CONCRETE_GETS``.

    Deriving from the committed snapshot makes the corpus self-maintaining: a
    new endpoint appears in the next capture as a visible diff to review.
    ``exclude`` adds a product's own exact paths to ``CORPUS_EXCLUDED_EXACT``.
    """
    spec = json.loads(openapi_path.read_text())
    paths: list[str] = []
    for path, ops in spec["paths"].items():
        if "get" not in ops:
            continue
        if "{" in path:
            paths.extend(CORPUS_CONCRETE_GETS.get(path, ()))
            continue
        if path.startswith(CORPUS_EXCLUDED_PREFIXES) or path in CORPUS_EXCLUDED_EXACT or path in exclude:
            continue
        paths.append(path)
    return sorted(paths)


async def settle(cycles: int = 10) -> None:
    """Yield the event loop a few times so ``create_task`` side effects land.

    Mock nodes fire sweeps via ``asyncio.create_task`` and command-ring
    status transitions ride background coroutines; a handful of zero-delay
    yields drains them without introducing wall-clock waits.
    """
    for _ in range(cycles):
        await asyncio.sleep(0)


async def serialized_poll(harness: Any) -> None:
    """Poll every registered node one at a time in sorted node-id order.

    Replicates ``poll_all_once``'s per-node policy exactly — OFFLINE-retry
    gating and the fget verb decision (new-node baseline / rejoin
    reclassification / cooldown) — but awaits each ``poll_node`` before
    starting the next instead of gathering them, eliminating cross-device
    ingest interleaving. Used for every act, including one that takes a
    single node offline (the live nodes must not be gathered there either).
    """
    from src.mesh.feature_data import ConnectionStatus

    gateway = harness.gateway
    for mac in sorted(gateway.registered_nodes):
        proxy = gateway.registered_nodes.get(mac)
        if proxy is None:
            continue
        offline_timeout = gateway.sweep_of(proxy).tuning["offline_timeout"]
        if proxy.status is ConnectionStatus.OFFLINE and not proxy.should_retry_offline(offline_timeout):
            continue  # same skip poll_all_once applies to offline nodes in backoff
        if proxy.status is ConnectionStatus.UNKNOWN:
            continue  # poll_all_once buckets only ONLINE/OFFLINE nodes
        domain_node = gateway._node_registry.get(mac) if gateway._node_registry is not None else None
        full_get = (
            proxy.needs_full_read or (domain_node is not None and domain_node.needs_full_get)
        ) and not proxy.fget_on_cooldown()
        await gateway.poll_node(proxy, full_get=full_get)
    await settle()


def neutralize_realtime_mock_loops(harness: Any) -> None:
    """Disarm mock-internal wall-clock timers before the first poll.

    A mock node may lazily start a real-time loop of its own
    (``asyncio.sleep(_sweep_interval_s)``) on its first ``handle_get``; it
    is not gated by ``MESH_AUTO_START_LOOPS`` and would fire at a
    wall-clock-dependent point mid-capture. Zeroing ``_sweep_interval_s``
    before the first poll keeps such events under the act script's explicit
    triggers only. Cancelling an already-armed ``_auto_task`` is defensive
    (a capture calls this before the first advertisement).
    """
    for node in harness.nodes.values():
        if getattr(node, "_sweep_interval_s", 0) and node._sweep_interval_s > 0:
            node._sweep_interval_s = 0.0
        auto_task = getattr(node, "_auto_task", None)
        if auto_task is not None:
            auto_task.cancel()
            node._auto_task = None


def _json_safe(value: Any) -> Any:
    """Convert a captured value tree to strict-JSON-serializable primitives."""
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(v) for v in value]
    if isinstance(value, bytes):
        return {"__bytes_hex__": value.hex()}
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "__NaN__"
        if math.isinf(value):
            return "__Infinity__" if value > 0 else "__-Infinity__"
        return value
    if value is None or isinstance(value, str | int | bool):
        return value
    return repr(value)


class GoldenRecorder:
    """Accumulates the two raw artifacts while the act script runs.

    One instance per capture run. Acts record responses through it; the
    product's capture returns ``artifacts()`` for the normalize → compare
    stage.

    The product names what its acts capture: ``hot_list_paths`` at the end of
    every act, ``device_get_templates`` for every scenario node in the full
    sweep, and ``corpus_excluded``, its own paths the full sweep skips.
    """

    def __init__(
        self,
        harness: Any,
        openapi_path: Path | None = None,
        *,
        hot_list_paths: tuple[str, ...] = (),
        device_get_templates: tuple[str, ...] = (),
        corpus_excluded: frozenset[str] = frozenset(),
    ) -> None:
        self._harness = harness
        # The snapshot the full sweep derives its fleet GETs from. The product's
        # test names it, since the snapshot is committed in the product's tree.
        self._openapi_path = openapi_path
        self._hot_list_paths = hot_list_paths
        self._device_get_templates = device_get_templates
        self._corpus_excluded = corpus_excluded
        self.api_corpus: dict[str, dict[str, Any]] = {}
        self.db_end_state: dict[str, list[dict[str, Any]]] = {}
        self._act = "A?"
        self._touched: list[str] = []

    # ── Act lifecycle ────────────────────────────────────────────────────

    def begin_act(self, name: str) -> None:
        self._act = name
        self._touched = []

    def touch(self, *node_ids: str) -> None:
        """Mark devices whose /view-model joins this act's hot-list capture."""
        for node_id in node_ids:
            if node_id not in self._touched:
                self._touched.append(node_id)

    # ── Artifact (a): API responses ──────────────────────────────────────

    def _store(self, method: str, key_path: str, resp: httpx.Response) -> None:
        entry_key = f"{self._act} {method} {key_path}"
        if entry_key in self.api_corpus:
            msg = f"duplicate corpus key {entry_key!r} — pass key= with a #suffix to disambiguate"
            raise ValueError(msg)
        try:
            body: Any = resp.json()
        except ValueError:
            body = resp.text
        self.api_corpus[entry_key] = {
            "path": key_path,
            "status": resp.status_code,
            "body": _json_safe(body),
        }

    async def record_get(self, path: str, *, key: str | None = None) -> httpx.Response:
        """GET ``path`` and record ``{status, body}``. ``key`` overrides the
        corpus key path — pass a template (or a ``#suffix``) when the real
        path contains a run-generated id or repeats within one act."""
        resp = await self._harness.client.get(path)
        self._store("GET", key or path, resp)
        return resp

    async def record_request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any | None = None,
        key: str | None = None,
    ) -> httpx.Response:
        """Send a scripted mutation and record its ``{status, body}``."""
        resp = await self._harness.client.request(method, path, json=json_body)
        self._store(method, key or path, resp)
        return resp

    async def capture_hot_list(self) -> None:
        """The ~6-endpoint per-act capture: fleet hot list + the
        touched devices' view-models."""
        for path in self._hot_list_paths:
            await self.record_get(path)
        for node_id in self._touched:
            await self.record_get(DEVICE_VIEW_MODEL_TEMPLATE.format(node_id=node_id))

    async def capture_full_corpus(self) -> None:
        """The final breadth sweep: every derived fleet GET + every
        device-scoped template instantiated for every scenario node."""
        if self._openapi_path is None:
            raise ValueError("capture_full_corpus needs the product's OpenAPI snapshot: pass openapi_path")
        for path in derive_fleet_get_paths(self._openapi_path, exclude=self._corpus_excluded):
            await self.record_get(path)
        for node_id in self._node_ids():
            for template in self._device_get_templates:
                await self.record_get(template.format(node_id=node_id))

    def _node_ids(self) -> list[str]:
        h = self._harness
        return [h.node_id_for(device_id) for device_id in sorted(h.nodes)]

    # ── Artifact (c): DB end-state dump ──────────────────────────────────

    def dump_db(self) -> None:
        """Dump ALL tables (not an allowlist, so a table nobody listed still
        counts), each table's rows sorted by primary key, values made
        strict-JSON-safe."""
        from sqlalchemy import MetaData, select

        from src.infrastructure.database import get_engine

        engine = get_engine()
        metadata = MetaData()
        metadata.reflect(bind=engine)
        dump: dict[str, list[dict[str, Any]]] = {}
        with engine.connect() as conn:
            for table_name in sorted(metadata.tables):
                table = metadata.tables[table_name]
                stmt = select(table)
                pk_columns = list(table.primary_key.columns)
                if pk_columns:
                    stmt = stmt.order_by(*pk_columns)
                rows = conn.execute(stmt).mappings().all()
                dump[table_name] = [_json_safe(dict(row)) for row in rows]
        self.db_end_state = dump

    def artifacts(self) -> dict[str, Any]:
        return {
            "api_corpus": self.api_corpus,
            "db_end_state": self.db_end_state,
        }


async def finish_act(recorder: GoldenRecorder, *, touched: tuple[str, ...] = ()) -> None:
    """Standard act epilogue: capture the hot list. Every act except
    the final breadth sweep ends through here."""
    recorder.touch(*touched)
    await recorder.capture_hot_list()
