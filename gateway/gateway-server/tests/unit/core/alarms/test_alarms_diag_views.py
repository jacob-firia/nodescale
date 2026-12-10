# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmsDiagViews — the four 'alarms' diag sub-views.

Builds a real AlarmRegistry + AlarmConfigCache (no mocking of the views
class itself) so the JSON-safety assertions exercise the actual reshaping
of tuple-keyed maps and the actual datetime handling.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytestmark = pytest.mark.unit


class _BuoySource:
    """A test pack's threshold source, which describes every buoy as red."""

    def channel_name(self, node_id: str, channel: int) -> str | None:
        return None

    def describe(self, node_id: str) -> dict[str, Any]:
        return {"buoy_colour": "red"}


def _make_registry_and_cache() -> tuple[Any, Any]:
    """Empty registry + cache (history_duration_hours kept small)."""
    from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache, AlarmRegistry

    cache = AlarmConfigCache()
    registry = AlarmRegistry(history_duration_hours=24, config_cache=cache)
    return registry, cache


def _seed_active_alarm(registry: Any, *, node_id: str = "node-1", alarm_id: int = 0) -> Any:
    """Create one active AlarmState on a manager and return it."""
    from src.core.alarms.entities.alarm_state import AlarmState

    mgr = registry.get_or_create(node_id)
    started = datetime(2026, 6, 9, 18, 0, 0, tzinfo=UTC)
    alarm = AlarmState(
        node_id=node_id,
        alarm_id=alarm_id,
        causality="threshold",
        feature_set="envsns",
        alarm_type="high_temperature",
        message="Probe over temp",
        started_at=started,
        current_value=95.0,
        threshold_trip=85.0,
        threshold_rtn=80.0,
    )
    mgr.active_alarms[(node_id, "envsns", alarm_id)] = alarm
    mgr.alarms_by_id[alarm.id] = alarm
    return alarm


def _make_views(registry: Any, cache: Any, store: Any = None) -> Any:
    from src.core.alarms.use_cases.queries.alarms_diag_views import AlarmsDiagViews

    return AlarmsDiagViews(registry, cache, store=store)


class _StubConfig:
    """The two NodeConfig fields the counts query reads."""

    def __init__(self, node_id: str, device_id: str) -> None:
        self.node_id = node_id
        self.device_id = device_id


class _StubStore:
    """A StorePort standing in for persistence, returning fixed configs.

    ``get_alarm_counts`` walks every commissioned node, so the store is
    what decides which nodes are in scope at all — an empty one yields
    zeroes no matter what the registry holds.
    """

    def __init__(self, configs: list[Any]) -> None:
        self._configs = configs

    def get_all(self, _record_type: Any) -> list[Any]:
        return list(self._configs)


class TestActive:
    def test_empty_registry_returns_zero_and_empty_list(self) -> None:
        registry, cache = _make_registry_and_cache()
        result = _make_views(registry, cache).active()
        assert result["total_active"] == 0
        assert result["alarms"] == []

    def test_active_alarm_uses_camelcase_detail_with_isoformat_datetimes(self) -> None:
        registry, cache = _make_registry_and_cache()
        _seed_active_alarm(registry)
        result = _make_views(registry, cache).active()

        assert result["total_active"] == 1
        alarm = result["alarms"][0]
        # build_alarm_detail emits camelCase via CamelModel.model_dump(mode="json").
        assert alarm["nodeId"] == "node-1"
        assert alarm["alarmId"] == 0
        # Datetime is ISO-8601 (T-separated), never a raw datetime or str() junk.
        assert alarm["timestamp"].startswith("2026-06-09T18:00:00")
        # Fully JSON-native: no default=str needed, no TypeError from tuple keys.
        json.dumps(result)

    def test_output_is_json_safe(self) -> None:
        registry, cache = _make_registry_and_cache()
        _seed_active_alarm(registry)
        blob = json.dumps(_make_views(registry, cache).active())
        assert "frozenset" not in blob
        assert "Mock" not in blob
        assert "<" not in blob


class TestConfig:
    def test_missing_node_id_returns_error(self) -> None:
        registry, cache = _make_registry_and_cache()
        result = _make_views(registry, cache).config("")
        assert result["error"] == "node_id required"

    def test_returns_the_source_s_description_and_the_thresholds(self) -> None:
        registry, cache = _make_registry_and_cache()
        cache.attach_source(_BuoySource())
        cache.set_thresholds_for_node(
            "node-1",
            [{"alarm_id": 0, "channel": 0, "threshold_trip": 40.0, "threshold_rtn": 38.0}],
        )
        result = _make_views(registry, cache).config("node-1")

        assert result == {
            "node_id": "node-1",
            "buoy_colour": "red",
            "thresholds": [{"alarm_id": 0, "channel": 0, "threshold_trip": 40.0, "threshold_rtn": 38.0}],
        }
        json.dumps(result)

    def test_without_a_source_only_the_thresholds(self) -> None:
        registry, cache = _make_registry_and_cache()
        result = _make_views(registry, cache).config("wp-unknown")
        assert result == {"node_id": "wp-unknown", "thresholds": []}


class TestSuppression:
    def test_empty_when_nothing_suppressed(self) -> None:
        registry, cache = _make_registry_and_cache()
        assert _make_views(registry, cache).suppression() == {"suppressed": []}

    def test_recent_ack_within_window_is_emitted_with_positive_expiry(self) -> None:
        registry, cache = _make_registry_and_cache()
        mgr = registry.get_or_create("node-1")
        # Acked 5 seconds ago → 25s left in the 30s window.
        mgr._recently_acked[("node-1", "envsns", 0)] = datetime.now(UTC) - timedelta(seconds=5)
        result = _make_views(registry, cache).suppression()

        records = result["suppressed"]
        assert len(records) == 1
        rec = records[0]
        assert rec["node_id"] == "node-1"
        assert rec["alarm_id"] == 0
        assert isinstance(rec["acked_at"], str)
        assert rec["acked_at"].endswith("+00:00")
        assert 20.0 <= rec["expires_in_seconds"] <= 30.0
        json.dumps(result)

    def test_elapsed_entry_is_filtered_never_negative(self) -> None:
        registry, cache = _make_registry_and_cache()
        mgr = registry.get_or_create("node-1")
        # Acked 100 seconds ago → window (30s) elapsed; must be filtered out.
        mgr._recently_acked[("node-1", "envsns", 0)] = datetime.now(UTC) - timedelta(seconds=100)
        assert _make_views(registry, cache).suppression() == {"suppressed": []}


class TestHistory:
    def test_missing_node_id_returns_error(self) -> None:
        registry, cache = _make_registry_and_cache()
        result = _make_views(registry, cache).history("")
        assert result["error"] == "node_id required"

    def test_unknown_node_returns_empty(self) -> None:
        registry, cache = _make_registry_and_cache()
        result = _make_views(registry, cache).history("wp-unknown")
        assert result["node_id"] == "wp-unknown"
        assert result["history"] == []

    def test_returns_last_20_newest_first_with_isoformat(self) -> None:
        registry, cache = _make_registry_and_cache()
        mgr = registry.get_or_create("node-1")
        # Append 25 archived records; only the last 20 survive, newest first.
        for i in range(25):
            mgr.alarm_history.append(
                {
                    "id": f"a{i}",
                    "node_id": "node-1",
                    "alarm_id": 0,
                    "started_at": datetime(2026, 6, 9, 18, 0, i, tzinfo=UTC),
                    "rtn_at": datetime(2026, 6, 9, 18, 1, i, tzinfo=UTC),
                    "acknowledged_at": None,
                    "returned_to_normal": True,
                }
            )
        result = _make_views(registry, cache).history("node-1")

        history = result["history"]
        assert len(history) == 20
        # Newest first: the last appended (i=24) is first.
        assert history[0]["id"] == "a24"
        assert history[-1]["id"] == "a5"
        # Raw datetimes became ISO strings.
        assert history[0]["started_at"].startswith("2026-06-09T18:00:24")
        assert history[0]["rtn_at"].startswith("2026-06-09T18:01:24")
        assert history[0]["acknowledged_at"] is None
        json.dumps(result)


class TestCounts:
    """The ``counts`` sub-view — the fleet alarm numbers the cloud heartbeat lifts.

    Distinct from every other view here: those describe alarms for a human
    reading diagnostic output, this one answers "how many demand attention
    right now" for a machine that will store the number and render it on a
    fleet roster. It delegates to the alarms context's own
    ``get_alarm_counts`` query rather than recounting, so the number on the
    cloud roster and the number on the gateway's own alarm page cannot drift.
    """

    def test_no_store_returns_zeroes_not_an_error(self) -> None:
        """A gateway with no persistence store still answers with numbers.

        Zero here is honest: no configs means no nodes means no alarms.
        The heartbeat's null (no data) case is the *view being absent*, not
        this one.
        """
        registry, cache = _make_registry_and_cache()
        result = _make_views(registry, cache).counts()

        assert result["annunciated"] == 0
        assert result["active_unacknowledged"] == 0
        json.dumps(result)

    def test_counts_an_active_unacknowledged_alarm(self) -> None:
        """One tripped, unacknowledged alarm lands in both numbers.

        ``annunciated`` is the roster number (everything not returned-to-normal)
        and ``active_unacknowledged`` is the subset nobody has looked at, so a
        fresh trip is counted by both.
        """
        registry, cache = _make_registry_and_cache()
        _seed_active_alarm(registry)
        store = _StubStore([_StubConfig("node-1", "aa:bb:cc:dd:ee:ff")])

        result = _make_views(registry, cache, store=store).counts()

        assert result["annunciated"] == 1
        assert result["active_unacknowledged"] == 1

    def test_acknowledged_alarm_still_annunciated_but_not_unacknowledged(self) -> None:
        """Acknowledging an alarm does not make the condition go away.

        This is the split that earns the second field: the site still has a
        live problem (``annunciated`` stays 1) but somebody has seen it
        (``active_unacknowledged`` drops to 0).
        """
        registry, cache = _make_registry_and_cache()
        alarm = _seed_active_alarm(registry)
        alarm.acknowledged = True
        store = _StubStore([_StubConfig("node-1", "aa:bb:cc:dd:ee:ff")])

        result = _make_views(registry, cache, store=store).counts()

        assert result["annunciated"] == 1
        assert result["active_unacknowledged"] == 0

    def test_returned_to_normal_alarm_is_not_annunciated(self) -> None:
        """A recovered alarm is history, not a live condition.

        Counting it would leave a site reading "alarmed" forever after a
        transient trip nobody cleared from the list.
        """
        registry, cache = _make_registry_and_cache()
        alarm = _seed_active_alarm(registry)
        alarm.returned_to_normal = True
        store = _StubStore([_StubConfig("node-1", "aa:bb:cc:dd:ee:ff")])

        result = _make_views(registry, cache, store=store).counts()

        assert result["annunciated"] == 0
        assert result["rtn"] == 1

    def test_keys_are_snake_case_like_the_rest_of_the_diag_lane(self) -> None:
        """Pinned because the underlying model defaults to camelCase.

        ``AlarmCountsResponse`` is a ``CamelModel``, so a plain ``model_dump()``
        would emit ``activeUnacknowledged`` -- correct for the frontend route
        that shares the model, wrong for this lane, where every handler and all
        five reads the heartbeat already performs are snake_case. Losing the
        explicit ``by_alias=False`` renames these keys silently, and the
        consumer that breaks is a once-a-minute payload nobody is watching.
        """
        registry, cache = _make_registry_and_cache()
        result = _make_views(registry, cache).counts()

        assert "active_unacknowledged" in result
        assert "activeUnacknowledged" not in result

    def test_output_is_json_safe(self) -> None:
        registry, cache = _make_registry_and_cache()
        _seed_active_alarm(registry)
        store = _StubStore([_StubConfig("node-1", "aa:bb:cc:dd:ee:ff")])
        blob = json.dumps(_make_views(registry, cache, store=store).counts())
        assert "Mock" not in blob
        assert "<" not in blob
