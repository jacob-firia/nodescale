# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for get_alarm_counts query."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.alarms.use_cases.queries.get_alarm_counts import get_alarm_counts

pytestmark = pytest.mark.unit


def _make_alarm_dict(*, returned_to_normal: bool, acknowledged: bool, causality: str = "threshold") -> dict:
    return {
        "returned_to_normal": returned_to_normal,
        "acknowledged": acknowledged,
        "causality": causality,
    }


def _make_mgr(alarm_dicts: list[dict]) -> MagicMock:
    """Build a minimal AlarmManager mock with the given alarm history."""
    mgr = MagicMock()
    mgr.active_alarms = {}
    mgr.alarm_history = MagicMock()
    mgr.alarm_history.get_all.return_value = []
    # Patch get_merged_alarm_history by building active_alarms from dicts
    # (get_merged_alarm_history reads mgr.active_alarms.values() + mgr.alarm_history.get_all())
    mgr.active_alarms = {i: _make_alarm_state(d) for i, d in enumerate(alarm_dicts)}
    return mgr


def _make_alarm_state(d: dict) -> MagicMock:
    a = MagicMock()
    a.to_dict.return_value = d
    return a


class TestGetAlarmCounts:
    def test_no_alarms_returns_zero_counts(self):
        """When no alarms exist, all counts are zero."""
        result = get_alarm_counts(store=None, alarm_registry={})

        assert result.active_unacknowledged == 0
        assert result.active_acknowledged == 0
        assert result.rtn == 0
        assert result.total == 0
        assert result.annunciated == 0

    def test_counts_match_alarm_states(self):
        """Active-unacked, active-acked, and RTN alarms are counted separately."""
        # Build a minimal store with one config
        store = MagicMock()
        cfg = MagicMock()
        cfg.node_id = "node-1"
        cfg.device_id = "AA:BB:CC:DD:EE:01"

        active_unacked = _make_alarm_dict(returned_to_normal=False, acknowledged=False)
        active_acked = _make_alarm_dict(returned_to_normal=False, acknowledged=True)
        rtn_unacked = _make_alarm_dict(returned_to_normal=True, acknowledged=False)

        mgr = _make_mgr([active_unacked, active_acked, rtn_unacked])
        # Patch alarm_history so get_merged_alarm_history sees no archived records
        mgr.alarm_history.get_all.return_value = []

        alarm_registry = MagicMock()
        alarm_registry.get.side_effect = lambda wp: mgr if wp == "node-1" else None

        import src.core.alarms.use_cases.queries.get_alarm_counts as _mod

        original = _mod.get_all_configs

        def fake_configs(_store):
            return [cfg]

        _mod.get_all_configs = fake_configs
        try:
            result = get_alarm_counts(store=store, alarm_registry=alarm_registry)
        finally:
            _mod.get_all_configs = original

        assert result.active_unacknowledged == 1
        assert result.active_acknowledged == 1
        assert result.rtn == 1
        assert result.total == 3
        # The live pair annunciate; the recovered one does not. Acknowledgement
        # says an operator has seen a condition, not that it ended.
        assert result.annunciated == 2

    def test_annunciated_excludes_every_returned_alarm(self):
        """Recovered alarms are history whether or not anyone acknowledged them.

        The case that went wrong is the unacknowledged one: it stayed in the live count
        and painted rosters red on devices that had already recovered.
        """
        store = MagicMock()
        cfg = MagicMock()
        cfg.node_id = "node-1"
        cfg.device_id = "AA:BB:CC:DD:EE:01"

        mgr = _make_mgr(
            [
                _make_alarm_dict(returned_to_normal=True, acknowledged=False),
                _make_alarm_dict(returned_to_normal=True, acknowledged=True),
            ]
        )
        mgr.alarm_history.get_all.return_value = []

        alarm_registry = MagicMock()
        alarm_registry.get.side_effect = lambda wp: mgr if wp == "node-1" else None

        import src.core.alarms.use_cases.queries.get_alarm_counts as _mod

        original = _mod.get_all_configs
        _mod.get_all_configs = lambda _store: [cfg]
        try:
            result = get_alarm_counts(store=store, alarm_registry=alarm_registry)
        finally:
            _mod.get_all_configs = original

        assert result.annunciated == 0
        # Still reported, still reachable -- excluded from the live count, not erased.
        assert result.rtn == 1
        # `total` is everything on record in scope -- the number of rows the
        # Alarms page shows under "All". A recovered-and-acknowledged alarm is
        # fully handled, so it sits in no named bucket, and it is still on
        # record, so it counts here. The three buckets are therefore a
        # partition of the *live-or-unresolved* alarms, not of `total`.
        assert result.total == 2

    def test_an_archived_record_counts_as_returned_whatever_it_stores(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """History holds alarms that left the active set; each one has ended.

        A record archived before its flag was set still counts as returned to
        normal, and counting it leaves the stored record as it was.
        """
        store = MagicMock()
        cfg = MagicMock()
        cfg.node_id = "node-1"
        cfg.device_id = "AA:BB:CC:DD:EE:01"

        archived = {"acknowledged": False, "causality": "rate"}
        mgr = _make_mgr([])
        mgr.alarm_history.get_all.return_value = [archived]

        alarm_registry = MagicMock()
        alarm_registry.get.side_effect = lambda wp: mgr if wp == "node-1" else None

        monkeypatch.setattr("src.core.alarms.use_cases.queries.get_alarm_counts.get_all_configs", lambda _store: [cfg])
        result = get_alarm_counts(store=store, alarm_registry=alarm_registry)

        assert (result.rtn, result.active_unacknowledged, result.annunciated, result.total) == (1, 0, 0, 1)
        assert result.by_causality.rate == 1
        assert archived == {"acknowledged": False, "causality": "rate"}
