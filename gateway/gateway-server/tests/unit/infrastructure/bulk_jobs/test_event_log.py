# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for in-memory event log."""

import pytest

from src.core.shared.bulk_jobs.event_log import EventLog


@pytest.mark.unit
class TestEventLog:
    def test_log_event(self) -> None:
        log = EventLog(max_events=100)
        log.record("rollout-1", "created", actor="admin")
        events = log.get_events("rollout-1")
        assert len(events) == 1
        assert events[0].event_type == "created"
        assert events[0].actor == "admin"
        assert events[0].job_id == "rollout-1"

    def test_log_event_with_details(self) -> None:
        log = EventLog(max_events=100)
        log.record("job-1", "started", details={"count": 5})
        events = log.get_events("job-1")
        assert events[0].details == {"count": 5}

    def test_events_ordered_chronologically(self) -> None:
        log = EventLog(max_events=100)
        log.record("job-1", "created")
        log.record("job-1", "started")
        log.record("job-1", "completed")
        events = log.get_events("job-1")
        assert [e.event_type for e in events] == ["created", "started", "completed"]

    def test_get_events_filters_by_job_id(self) -> None:
        log = EventLog(max_events=100)
        log.record("job-1", "created")
        log.record("job-2", "created")
        log.record("job-1", "started")
        assert len(log.get_events("job-1")) == 2
        assert len(log.get_events("job-2")) == 1

    def test_max_events_caps_total(self) -> None:
        log = EventLog(max_events=5)
        for i in range(10):
            log.record(f"job-{i}", "created")
        # Only the 5 most recent events survive
        assert log.total_count == 5

    def test_get_all_events(self) -> None:
        log = EventLog(max_events=100)
        log.record("job-1", "created")
        log.record("job-2", "created")
        all_events = log.get_all_events()
        assert len(all_events) == 2

    def test_empty_log_returns_empty_list(self) -> None:
        log = EventLog(max_events=100)
        assert log.get_events("nonexistent") == []
