# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Golden-master normalization table.

The oracle strategy is normalize-then-exact-compare: every run-varying field is
mapped to a run-independent form by CLASS, then the artifacts are compared
byte-for-byte. The table below is data, not a closed list — when the
reproducibility gate (``GOLDEN_CHECK_REPRO``) finds a flaky field, the fix is a
one-line class assignment reviewed like any code change.

Field classes:

- Wall timestamps        → ``"__TS__"`` sentinel (ALL timestamps, deliberately:
  several paths hardcall ``datetime.now(UTC)`` bypassing the injectable clock).
- Durations / uptimes    → same sentinel. ``uptime`` is NOT in
  ``view_model_cache.time_volatile_fields()``, so the VM diff gate never
  strips it — it must be normalized here.
- Generated ids          → first-seen stable aliasing (``«id-1»``, ``«id-2»``…)
  via one :class:`IdAliaser` spanning all three artifacts, preserving
  referential integrity (a command UUID in the command ring and in the event
  log must alias identically).
- Host metrics, tempfile names → sentinel (reuses the ``VOLATILE_KEYS``
  precedent from ``tests/snapshots/_helpers.py``).
- Noisy analog           → sentinel (mock readings drawn in a wall-raced
  order; the value members only, see the class comment).
- A product's own fields → the same two classes, named by the product's golden
  through :class:`ProductKeys` (its packs know which of their fields move with
  the wall clock or with mock physics; the core does not).
- Entity lists           → sorted by natural key; semantically-ordered lists
  (event logs, state chains) keep their order.
- Everything else        → untouched (clean floats are already
  shortest-decimal-stable via the codec's ``:.7g`` canonicalization).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from src.core.shared.wall_clock_fields import WALL_CLOCK_FIELDS
from tests.snapshots._helpers import VOLATILE_KEYS, VOLATILE_SENTINEL

TS_SENTINEL = "__TS__"

# ── Class: wall timestamps → "__TS__" ────────────────────────────────────────

WALL_TIMESTAMP_KEYS = frozenset(
    {
        "timestamp",
        "ts",
        "time",
        "date",
        "lastSeen",
        "last_seen",
        "lastHeard",
        "last_heard",
        "lastMeshPoll",
        "last_mesh_poll",
        "lastContact",
        "last_contact",
        # Wall timestamps under suffixes no predicate catches: a pack view
        # model's lastUpdated. A pack's own (a summary window's start, now minus a
        # fixed window) are its wall_clock_fields, read below.
        "lastUpdated",
        "last_updated",
        # The mesh map's graph read time (``now()`` when the border router is
        # read) — a wall timestamp under a suffix no predicate catches.
        "asOf",
        "as_of",
    }
)


def is_wall_timestamp_key(key: str) -> bool:
    """Key-set plus predicate: catches createdAt/uploaded_at/…Timestamp forms.

    ``…Iso`` / ``…_iso``: the sync manager's
    ``lastDriftDetectedIso`` is a wall timestamp under a suffix no other rule
    caught.
    """
    return (
        key in WALL_TIMESTAMP_KEYS
        or key in WALL_CLOCK_FIELDS.names()
        or (len(key) > 2 and key.endswith(("At", "Iso")))
        or key.endswith(("_at", "_iso", "Timestamp", "_timestamp", "_ts"))
    )


# ── Class: durations / uptimes → "__TS__" ────────────────────────────────────

# 'uptime' must be listed EXPLICITLY — it is absent from
# view_model_cache.time_volatile_fields() (which only strips last_seen /
# seconds_since_last_heard from the emit diff), so nothing upstream masks it.
DURATION_KEYS = frozenset(
    {
        "uptime",
        "uptimeSeconds",
        "uptime_seconds",
        "uptimeFormatted",
        "uptime_formatted",
        "secondsSinceLastHeard",
        "seconds_since_last_heard",
        "secondsSinceLastSeen",
        "seconds_since_last_seen",
        # Alarm rows carry a wall-derived elapsed-ms
        # duration (now - raise time via the real clock).
        "duration",
        "durationMs",
        "duration_ms",
    }
)


def is_duration_key(key: str) -> bool:
    return key in DURATION_KEYS or key.startswith(("uptime", "secondsSince", "seconds_since"))


# ── Class: generated ids → first-seen stable aliasing ────────────────────────

ID_ALIAS_KEYS = frozenset(
    {
        "requestId",
        "request_id",
        "boot_id",
        "bootId",
        "commandId",
        "command_id",
        "jobId",
        "job_id",
        "bulkJobId",
        "bulk_job_id",
        "rolloutId",
        "rollout_id",
    }
)

# Event SEQUENCE numbers — sentinel, NOT aliased (found by the repro gate):
# an event id is an ordinal that moves with every event recorded
# before it, so aliasing it would let one extra event shift every later
# «id-N» token in the run. A sentinel keeps alias numbering count-invariant.
SEQ_SENTINEL = "__SEQ__"
EVENT_SEQ_KEYS = frozenset({"eventId", "event_id"})

# Any string VALUE shaped like a UUID is aliased regardless of key, so a
# generated id embedded under an unanticipated key still keeps referential
# integrity instead of flaking the compare.
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


class IdAliaser:
    """First-seen stable aliasing: value → ``«id-N»`` in encounter order.

    One instance must span all three artifacts of a capture (see
    :func:`normalize_artifacts`) so the same generated id aliases identically
    everywhere it appears.
    """

    def __init__(self) -> None:
        self._aliases: dict[Any, str] = {}

    def alias(self, value: Any) -> Any:
        if value is None:
            return None
        token = self._aliases.get(value)
        if token is None:
            token = f"«id-{len(self._aliases) + 1}»"
            self._aliases[value] = token
        return token


# ── Classes reusing the snapshot tier's VOLATILE_KEYS precedent ──────────────

# cpuPct/memoryPct/diskPct (gateway/site system blocks, psutil-derived):
# process metrics, same class as the snapshot four.
# vpn (gateway status and the site's network block) is the machine's own
# Tailscale state: `active` on a laptop running it, `unavailable` on CI.
HOST_METRIC_KEYS = frozenset(
    {"cpuUsage", "memoryUsage", "diskUsage", "networkLatency", "cpuPct", "memoryPct", "diskPct", "vpn"}
)
TEMPFILE_KEYS = frozenset({"filename"})

# A key the gateway generates on first use: the site key's public point, its
# fingerprint and the console line that carries the point
# (GET /api/v1/firmware/site-key). A new key each run; its shape stays visible.
GENERATED_KEY_KEYS = frozenset({"point", "fingerprint", "joinLine"})

# Twin-Wins drift entries (found by the repro gate): the sync manager's
# drift re-detection/retry cadence is real-monotonic, so WHICH mid-act VM
# recompute first carries a driftAlarms entry — and its attemptCount — is
# wall-raced. Sentinel the whole list; drift/queue SEMANTICS stay visible
# through the deterministic properties/sync corpus entries (the node-rejoin act
# captures the queued and after-rejoin states explicitly).
TWIN_WINS_RACE_KEYS = frozenset({"driftAlarms", "drift_alarms"})

# Per-poll random mock telemetry (found by the repro gate): the mock
# fleet draws meshRssi fresh from the seeded GLOBAL RNG on every poll
# (base_node._generate_node_data), so the VALUE at any given capture
# point is coupled to the global draw ORDER — one wall-raced expedited poll
# (e.g. the rejoin observer's) shifts every later draw. The value is mock
# noise with no parity signal; presence/absence (null when unreported) is
# preserved by the None-passthrough.
RNG_DRAW_ORDER_KEYS = frozenset(
    {
        "meshRssi",
        "mesh_rssi",
        "rssiPercent",
        "rssi_percent",
        "signalStrength",
        "signal_strength",
        # A mesh-map uplink carries its node's meshRssi under this name.
        "rssiDbm",
        "rssi_dbm",
    }
)

# Mock battery state (found by the repro gate): every node's battery is
# SEEDED at construction from the SHARED, seeded `sim_rng`
# (`base_node.__init__`: `initial_discharge_wh = sim_rng.uniform(7.5, 90.0)`,
# plus vBat/iBat/vIn/tmpBat), then evolves through the SIL battery model for the
# rest of the run. So the value at any capture point is a function of BOTH the
# global draw ORDER at fleet construction — which node initialised first — and
# how much simulated time elapsed before the sweep. Same class as
# RNG_DRAW_ORDER_KEYS, named separately because the draw happens once at init
# rather than per poll.
#
# This was already in the baseline before it was diagnosed: node-1's demo
# `batterySoc` read 49 in three captures and 84 in every one after a change
# whose entire content was a docstring reword, which cannot move a battery.
# `GOLDEN_CHECK_REPRO=1` on the demo master fails for the same fields, so the
# divergence reproduces WITHIN one process and is not a load artifact.
#
# No act asserts a battery value (nothing in `_acts.py` writes `batSocSet` or
# reads `batterySoc`), so the sentinel costs no coverage: presence/absence is
# preserved by the None-passthrough, and the schema is pinned by the OpenAPI
# snapshot tier rather than here.
#
# Dispatched through the noisy-analog branch, NOT the unconditional one:
# under `advanced/values` these keys name a twin-sync ENVELOPE
# (`{reported, desired, syncStatus, queuedAt, sentAt, errorMessage,
# pollsSinceSent}`), and only the value members are unreproducible. Sentinelling
# the envelope wholesale would erase the sync state the twin acts do assert.
BATTERY_SEED_KEYS = frozenset(
    {
        "batterySoc",
        "battery_soc",
        "batSoc",
        "batteryLevel",
        "battery_level",
        "batteryVoltage",
        "battery_voltage",
        "vBat",
        "iBat",
        "vIn",
        "tmpBat",
    }
)

# Coupling tripwire: the camelCase members below are lifted from
# tests/snapshots/_helpers.VOLATILE_KEYS (:14-48). If that set drops one, this
# table must be re-reviewed rather than silently diverging.
_REUSED_FROM_SNAPSHOTS = {
    "cpuUsage",
    "memoryUsage",
    "diskUsage",
    "networkLatency",
    "filename",
}
if not _REUSED_FROM_SNAPSHOTS <= VOLATILE_KEYS:
    _missing = sorted(_REUSED_FROM_SNAPSHOTS - VOLATILE_KEYS)
    msg = f"tests/snapshots/_helpers.VOLATILE_KEYS no longer covers {_missing}"
    raise RuntimeError(msg)

# ── Class: noisy analog → sentinel ───────────────────────────────────────────

# A reading the mock draws or simulates in a wall-raced order masks to the
# sentinel, value members only (see ANALOG_VALUE_MEMBERS). The core's own are
# the battery readings above; a product names its sensors' readings in
# ProductKeys.noisy_analog. Rounding does not do instead: a wall-raced extra
# poll moves a simulated value past any rounding, and a rounded near-zero still
# leaks the sign of zero ("0.0" vs "-0.0").

# The advanced/values corpus nests each property's value under its prop key:
# ``"<prop>": {"reported": …, "desired": …, <sync-state…>}`` — the members
# holding the analog VALUE when the parent key is a noisy-analog key.
ANALOG_VALUE_MEMBERS = frozenset({"reported", "desired"})

# ── Class: list ordering ─────────────────────────────────────────────────────

# Entity lists reachable under these parent keys are sorted by natural key.
SORTABLE_PARENT_KEYS = frozenset(
    {
        "items",
        "nodes",
        "alarms",
        "tags",
        "rollouts",
        "devices",
        "stations",
        "jobs",
        "profiles",
        "overlays",
    }
)

# Semantically-ordered lists: order IS the signal — never sorted.
ORDERED_PARENT_KEYS = frozenset(
    {
        "stateChain",
        "state_chain",
        "events",
        "eventLog",
        "event_log",
        "history",
        "trace",
        "transcript",
        "chain",
        "log",
        "entries",
    }
)

# Tried in order; the first key present in EVERY element of a list wins.
NATURAL_KEY_CANDIDATES = (
    "nodeId",
    "node_id",
    "deviceId",
    "device_id",
    "mac",
    "alarmId",
    "alarm_id",
    "propKey",
    "id",
    "name",
)

# ── A product's own fields ───────────────────────────────────────────────────


@dataclass(frozen=True)
class ProductKeys:
    """The fields of one product's answers that vary per run, by class.

    ``volatile`` masks to the volatile sentinel wherever the key appears, as
    the host metrics do: a value computed from the wall clock, say.
    ``noisy_analog`` masks the way the battery readings do: the value, or an
    advanced/values envelope's value members, while its sync state stays
    visible. The product's golden passes its own to :func:`normalize_artifacts`.
    """

    volatile: frozenset[str] = frozenset()
    noisy_analog: frozenset[str] = frozenset()


# ── The normalizer ───────────────────────────────────────────────────────────


def _sort_token(value: Any) -> tuple[int, Any]:
    """Total-order sort key that never compares mixed types."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return (1, str(value))
    return (0, value)


def _natural_key_of(items: Sequence[Mapping[str, Any]]) -> str | None:
    for candidate in NATURAL_KEY_CANDIDATES:
        if all(candidate in item for item in items):
            return candidate
    return None


class GoldenNormalizer:
    """Applies the normalization table (this module's docstring) to captured artifacts.

    One instance per capture/compare run — the shared :class:`IdAliaser` is
    what preserves cross-artifact referential integrity. Dict keys are walked
    in sorted order and sortable lists are sorted BEFORE descending, so alias
    numbering is canonical (independent of capture-side iteration order).

    Unlike ``mask_volatile``, sentinel classes preserve ``None``: a field
    flipping between absent/None and populated is drift the oracle must see.
    """

    def __init__(self, product: ProductKeys | None = None) -> None:
        self.aliaser = IdAliaser()
        keys = product or ProductKeys()
        self._volatile = keys.volatile
        self._noisy_analog = BATTERY_SEED_KEYS | keys.noisy_analog

    def normalize(self, obj: Any, parent_key: str | None = None) -> Any:
        if isinstance(obj, Mapping):
            return self._normalize_mapping(obj)
        if isinstance(obj, list):
            return self._normalize_list(obj, parent_key)
        if isinstance(obj, str) and _UUID_RE.match(obj):
            return self.aliaser.alias(obj)
        return obj

    def to_json(self, obj: Any) -> str:
        """Object keys: ``sort_keys=True, indent=2`` everywhere."""
        return json.dumps(self.normalize(obj), sort_keys=True, indent=2, ensure_ascii=False)

    def _normalize_mapping(self, obj: Mapping[Any, Any]) -> dict[Any, Any]:
        out: dict[Any, Any] = {}
        for key in sorted(obj, key=str):
            value = obj[key]
            normalized = self._normalize_field(key, value)
            out[key] = normalized
        return out

    def _normalize_field(self, key: Any, value: Any) -> Any:
        if not isinstance(key, str):
            return self.normalize(value)
        if value is None:
            return None
        if is_wall_timestamp_key(key) or is_duration_key(key):
            return TS_SENTINEL
        if key in EVENT_SEQ_KEYS:
            return SEQ_SENTINEL
        if key in ID_ALIAS_KEYS:
            return self.aliaser.alias(value)
        if (
            key in HOST_METRIC_KEYS
            or key in TEMPFILE_KEYS
            or key in GENERATED_KEY_KEYS
            or key in TWIN_WINS_RACE_KEYS
            or key in RNG_DRAW_ORDER_KEYS
            or key in self._volatile
        ):
            return VOLATILE_SENTINEL
        if key in self._noisy_analog:
            if isinstance(value, Mapping):
                # advanced/values nests the analog under its prop key — mask
                # the value members, dispatch the sync-state rest normally.
                return {
                    member: (
                        VOLATILE_SENTINEL
                        if member in ANALOG_VALUE_MEMBERS and value[member] is not None
                        else self._normalize_field(member, value[member])
                    )
                    for member in sorted(value, key=str)
                }
            return VOLATILE_SENTINEL
        return self.normalize(value, parent_key=key)

    def _normalize_list(self, obj: list[Any], parent_key: str | None) -> list[Any]:
        items = list(obj)
        if parent_key in ORDERED_PARENT_KEYS:
            return [self.normalize(item) for item in items]
        if parent_key in SORTABLE_PARENT_KEYS and items and all(isinstance(item, Mapping) for item in items):
            natural_key = _natural_key_of(items)
            if natural_key is not None:
                # Sort on RAW values so alias numbering follows sorted order.
                items = sorted(items, key=lambda item: _sort_token(item[natural_key]))
        return [self.normalize(item) for item in items]


def normalize_artifacts(artifacts: Mapping[str, Any], product: ProductKeys | None = None) -> dict[str, Any]:
    """Normalize a full artifact set with ONE shared aliaser.

    Both the capture path (writing ``master/``) and the compare path must use
    this entry point: aliases are assigned first-seen in sorted-artifact-name
    order, so identical behavior yields identical tokens on both sides.
    ``product`` names the product's own run-varying fields.
    """
    normalizer = GoldenNormalizer(product)
    return {name: normalizer.normalize(artifacts[name]) for name in sorted(artifacts)}


# ── DORMANT: dense PK renumbering (the fallback should PKs ever drift) ───────


def renumber_autoincrement_pks(
    rows: Sequence[Mapping[str, Any]],
    pk_column: str = "id",
) -> tuple[list[dict[str, Any]], dict[Any, int]]:
    """Per-table dense PK renumbering for the DB end-state dump. DORMANT.

    Serialized polls are believed to make autoincrement PKs deterministic;
    this helper is the designed fallback and is deliberately NOT wired into
    :class:`GoldenNormalizer`. Wire it into the db_end_state path only if the
    reproducibility gate (``GOLDEN_CHECK_REPRO``) flakes on PK
    drift. Returns ``(renumbered_rows, old_pk -> new_pk mapping)`` — the caller
    must apply the same mapping to any foreign-key columns referencing this
    table's PKs.
    """
    ordered = sorted(rows, key=lambda row: _sort_token(row[pk_column]))
    mapping = {row[pk_column]: index for index, row in enumerate(ordered, start=1)}
    renumbered = [{**row, pk_column: mapping[row[pk_column]]} for row in ordered]
    return renumbered, mapping
