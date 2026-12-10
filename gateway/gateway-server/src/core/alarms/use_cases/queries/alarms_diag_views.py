# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Diag-socket sub-views over the live alarm runtime.

Backs the ``alarms`` diag command (routed by
``src.core.observability.use_cases.diag_handlers.handle_alarms``). The
builders live here in the alarms context -- not in diag_handlers -- because
they import alarm code, and ``src.core.alarms`` is in the ``context_isolation``
independence list in ``.importlinter``: core bounded contexts must not import
each other, and ``diag_handlers`` (in ``core.observability``) is one such
context. The composition root constructs an :class:`AlarmsDiagViews` and
puts it on ``app.state``, so diag_handlers receives it as a runtime
object like every other handler dependency.

Every method returns a plain JSON-safe dict. The diag routes envelope the
result straight into a JSON response, and two real hazards in the alarm
runtime mean a permissive fallback encoder would not be enough on its own:

1. ``AlarmManager.active_alarms`` / ``_recently_acked`` and
   ``AlarmConfigCache._thresholds`` are TUPLE-KEYED dicts. ``json.dumps``
   *raises ``TypeError``* on tuple keys -- so every map is reshaped into a
   record *list* here, never emitted as dict keys.
2. ``AlarmState.to_dict()`` returns RAW datetimes. ``active()`` routes them
   through ``build_alarm_detail(...).model_dump(mode="json")`` (camelCase,
   ISO-8601 -- matching the alarm list endpoint), and ``history()`` isoformats them
   explicitly.

Keying convention: everything is keyed by **node_id** (e.g. ``wp-...``),
not MAC -- both the registry and the threshold cache key on node_id. Find
a node_id via the ``twins`` diag command.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from src.core.alarms.use_cases.queries.build_alarm_detail import build_alarm_detail
from src.core.shared.clock import now

# Datetime fields in an AlarmState.to_dict() record that history() must isoformat.
_HISTORY_DATETIME_KEYS = (
    "started_at",
    "acknowledged_at",
    "rtn_at",
    "previous_rtn_at",
    "trip_at",
)

# How many archived-history entries history() returns for one node.
_HISTORY_LIMIT = 20


class AlarmsDiagViews:
    """Read-only diag views over a live AlarmRegistry + AlarmConfigCache."""

    def __init__(
        self,
        alarm_registry: Any,
        alarm_config_cache: Any,
        store: Any = None,
        node_registry: Any = None,
    ) -> None:
        self._registry = alarm_registry
        self._config_cache = alarm_config_cache
        # Only ``counts()`` needs these two, and only to scope the walk to
        # commissioned, in-service nodes. Both default to None so a caller
        # that wants the four alarm sub-views is unchanged -- and so a
        # partially-wired startup yields honest zeroes rather than an import
        # error at construction.
        self._store = store
        self._node_registry = node_registry

    def active(self) -> dict[str, Any]:
        """What's latched, in what ISA-18.2-ish state, across the whole fleet.

        Reuses ``build_alarm_detail`` -- the builder the alarm list endpoint
        uses -- so fields match the operator UI (camelCase:
        ``alarmId``, ``causality``, ``featureSet``, ``startedAt``, ``rtnAt``,
        ``acknowledged``, ``occurrenceCount``, ``currentValue``, ``thresholdTrip``,
        ...). The plain ``node_id`` is used as the display name
        (AlarmState carries no display name).
        """
        alarms: list[dict[str, Any]] = []
        for node_id, manager in self._registry.all_managers().items():
            for alarm in manager.active_alarms.values():
                detail = build_alarm_detail(
                    node_id=node_id,
                    node_name=node_id,
                    alarm_dict=alarm.to_dict(),
                    mac_address=alarm.device_id,
                )
                alarms.append(cast("dict[str, Any]", detail.model_dump(mode="json")))
        return {
            "total_active": self._registry.count_active_alarms(),
            "alarms": alarms,
        }

    def counts(self) -> dict[str, Any]:
        """Fleet alarm counts — the numbers a badge, a KPI tile, or a remote
        fleet roster shows.

        Unlike the other views here, this one is shaped for a *machine*: the
        cloud heartbeat lifts two of these numbers every minute so a fleet
        console can say whether a site has a live problem right now. The other
        views describe alarms for a human reading diagnostic output.

        Delegates to the context's own ``get_alarm_counts`` query rather than
        recounting, so the number the cloud renders and the number the
        gateway's own alarm page renders cannot drift apart. That query scopes
        the walk to commissioned nodes and skips ones an operator has taken
        out of service -- a parked row is not part of how the site is doing.

        Zeroes when the store is absent are honest, not a failure signal: no
        configs means no nodes in scope. A caller that must distinguish
        "no alarms" from "could not ask" distinguishes it by whether this view
        was reachable at all.

        **Keys are snake_case here, camelCase on ``/api/v1/alarms/counts``.**
        Same model, two spellings, deliberately: ``AlarmCountsResponse`` is a
        ``CamelModel`` because the frontend consumes that route, while the diag
        lane is snake_case in every handler and in every read the heartbeat
        already performs (``mesh_stall_seconds``, ``context_reset_count_24h``,
        ...). A lone camelCase read in that payload would look like a typo and
        eventually be "fixed" into one, so the dump is pinned by field name.
        """
        from src.core.alarms.use_cases.queries.get_alarm_counts import get_alarm_counts

        counts = get_alarm_counts(
            self._store,
            self._registry,
            node_registry=self._node_registry,
        )
        return cast("dict[str, Any]", counts.model_dump(mode="json", by_alias=False))

    def config(self, node_id: str) -> dict[str, Any]:
        """The EFFECTIVE thresholds governing one node.

        ``thresholds`` are the resolved per-alarm threshold configs (already
        plain dicts: ``alarm_id``, ``channel``, trip/rtn, and any keys of the
        source's own). Between the id and them come the fields the pack's threshold
        source gives for the device (``AlarmThresholdSource.describe``): where
        its thresholds come from, in that source's words.
        """
        if not node_id:
            return {"error": "node_id required", "hint": "alarms config <node_id>"}
        return {
            "node_id": node_id,
            **self._config_cache.describe(node_id),
            "thresholds": self._config_cache.get_thresholds_for_node(node_id),
        }

    def suppression(self) -> dict[str, Any]:
        """What is ack-suppressed right now (the 30s re-trigger suppression window).

        Each manager's ``_recently_acked`` map prunes LAZILY (entries are deleted
        only when re-read), so already-elapsed entries are filtered out here --
        ``expires_in_seconds`` is never negative.
        """
        current = now()
        records: list[dict[str, Any]] = []
        for manager in self._registry.all_managers().values():
            window = manager._ack_suppression_seconds
            for (node_id, feature_set, alarm_id), acked_at in manager._recently_acked.items():
                elapsed = (current - acked_at).total_seconds()
                remaining = window - elapsed
                if remaining <= 0:
                    continue
                records.append(
                    {
                        "node_id": node_id,
                        "feature_set": feature_set,
                        "alarm_id": alarm_id,
                        "acked_at": acked_at.isoformat(),
                        "expires_in_seconds": round(remaining, 1),
                    }
                )
        return {"suppressed": records}

    def history(self, node_id: str) -> dict[str, Any]:
        """Last 20 ARCHIVED (removed) alarms for one node, newest first.

        The history ring is written at archival, so it contains only alarms that
        have already been removed from ``active_alarms`` -- never currently-active
        ones. Datetimes are isoformatted (``AlarmState.to_dict`` returns raw
        datetimes; ``json.dumps`` would otherwise mangle them under default=str).
        """
        if not node_id:
            return {"error": "node_id required", "hint": "alarms history <node_id>"}
        manager = self._registry.get(node_id)
        if manager is None:
            return {"node_id": node_id, "history": []}
        # get_all() is oldest-first; take the tail then reverse to newest-first.
        tail = manager.alarm_history.get_all()[-_HISTORY_LIMIT:]
        history = [_isoformat_history_record(record) for record in reversed(tail)]
        return {"node_id": node_id, "history": history}


def _isoformat_history_record(record: dict[str, Any]) -> dict[str, Any]:
    """Copy a history record, isoformatting its datetime fields."""
    out = dict(record)
    for key in _HISTORY_DATETIME_KEYS:
        value = out.get(key)
        if isinstance(value, datetime):
            out[key] = value.isoformat()
    return out
