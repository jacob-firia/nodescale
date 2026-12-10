# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for GET /api/v1/firmware/rollouts/{rollout_id}/events.

Locks the contract that the events endpoint returns a typed
``list[AuditEventResponse]`` envelope with camelCase keys and monotonic IDs,
which the frontend ``AuditTimeline`` widget consumes via the OpenAPI-generated
Zod schema. An untyped ``list[dict[str, Any]]`` with snake_case keys would
make the frontend silently fail to decode every entry, leaving the timeline
empty.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from src.core.firmware.use_cases.rollout_coordinator import RolloutCoordinator
from src.core.firmware.use_cases.rollout_history_ring import RolloutHistoryRing
from src.core.firmware.use_cases.schemas.firmware_responses import AuditEventResponse
from src.core.shared.bulk_jobs.event_log import EventLog


def _build_event(
    *,
    event_id: int,
    rollout_id: str = "rollout-test-1234",
    event_type: str = "rollout_paused",
    actor: str = "api",
    details: dict[str, Any] | None = None,
) -> AuditEventResponse:
    return AuditEventResponse(
        id=event_id,
        rollout_id=rollout_id,
        event_type=event_type,
        actor=actor,
        timestamp=datetime(2026, 5, 6, 12, 34, 56, tzinfo=UTC),
        details=details,
    )


@pytest.mark.integration
class TestGetRolloutEventsAPI:
    """Tests for GET /api/v1/firmware/rollouts/{rollout_id}/events."""

    @pytest.mark.asyncio
    async def test_returns_empty_envelope_when_no_events(self, mock_app: Any) -> None:
        """An empty event list still wraps in the standard envelope."""
        mock_app.state.rollout_coordinator.get_rollout_events.return_value = []

        client = TestClient(mock_app)
        response = client.get("/api/v1/firmware/rollouts/rollout-1/events")

        assert response.status_code == 200
        body = response.json()
        assert body["data"] == []
        assert "meta" in body
        assert body["meta"]["apiVersion"] == "v1"

    @pytest.mark.asyncio
    async def test_returns_camelcase_keys_with_id_and_rollout_id(self, mock_app: Any) -> None:
        """Each item must use camelCase keys (id, rolloutId, eventType)."""
        mock_app.state.rollout_coordinator.get_rollout_events.return_value = [
            _build_event(
                event_id=0,
                rollout_id="rollout-abc",
                event_type="rollout_paused",
            ),
            _build_event(
                event_id=1,
                rollout_id="rollout-abc",
                event_type="device_trigger_sent",
                actor="system",
                details={
                    "device_id": "node-tst_node-3",
                    "processor": "coproc",
                    "target_version": "1.5",
                },
            ),
        ]

        client = TestClient(mock_app)
        response = client.get("/api/v1/firmware/rollouts/rollout-abc/events")

        assert response.status_code == 200
        items = response.json()["data"]
        assert len(items) == 2

        # camelCase keys present, snake_case keys absent
        first = items[0]
        assert set(first.keys()) == {"id", "rolloutId", "eventType", "actor", "timestamp", "details"}
        assert "rollout_id" not in first
        assert "event_type" not in first

        # Field shapes
        assert first["id"] == 0
        assert first["rolloutId"] == "rollout-abc"
        assert first["eventType"] == "rollout_paused"
        assert first["actor"] == "api"
        assert first["timestamp"] == "2026-05-06T12:34:56Z"
        assert first["details"] is None

        # Details dict is preserved verbatim — keys stay snake_case because
        # ``details: dict[str, Any]`` is not aliased by Pydantic. The frontend
        # presenter renders these generically, so this is intentional.
        second = items[1]
        assert second["eventType"] == "device_trigger_sent"
        assert second["actor"] == "system"
        assert second["details"] == {
            "device_id": "node-tst_node-3",
            "processor": "coproc",
            "target_version": "1.5",
        }

    @pytest.mark.asyncio
    async def test_ids_are_monotonic_within_response(self, mock_app: Any) -> None:
        """Event IDs in a single response must be strictly increasing."""
        mock_app.state.rollout_coordinator.get_rollout_events.return_value = [
            _build_event(event_id=i, event_type=f"event_{i}") for i in range(5)
        ]

        client = TestClient(mock_app)
        response = client.get("/api/v1/firmware/rollouts/rollout-x/events")

        ids = [item["id"] for item in response.json()["data"]]
        assert ids == [0, 1, 2, 3, 4]
        assert ids == sorted(ids)


def _coordinator(event_log: EventLog) -> RolloutCoordinator:
    """A coordinator with no database, settings file or task spawner, enough to read its event log."""
    return RolloutCoordinator(
        db=MagicMock(),
        node_adapter=None,
        event_log=event_log,
        history_ring=RolloutHistoryRing(),
        settings_path=Path("/nonexistent/firmware_settings.json"),
        spawner=MagicMock(),
    )


@pytest.mark.integration
class TestGetRolloutEventsApplicationFunction:
    """End-to-end test of the coordinator method that the route delegates to.

    Builds a real ``EventLog``, records events via its public API, then calls
    ``RolloutCoordinator.get_rollout_events`` to confirm IDs from the live
    counter make it into AuditEventResponse instances unchanged.
    """

    @pytest.mark.asyncio
    async def test_event_log_ids_propagate_to_response(self) -> None:
        """A real EventLog produces AuditEventResponse with monotonic IDs."""
        event_log = EventLog(max_events=100)
        rollout_id = "rollout-real-log"

        event_log.record(rollout_id, "rollout_created", actor="api")
        event_log.record(
            rollout_id,
            "device_trigger_sent",
            actor="system",
            details={"device_id": "N-1", "processor": "coproc", "target_version": "1.5"},
        )
        event_log.record(rollout_id, "rollout_paused", actor="api")

        responses = await _coordinator(event_log).get_rollout_events(rollout_id)

        assert [r.id for r in responses] == [0, 1, 2]
        assert [r.event_type for r in responses] == [
            "rollout_created",
            "device_trigger_sent",
            "rollout_paused",
        ]
        assert all(r.rollout_id == rollout_id for r in responses)
        assert responses[1].details == {
            "device_id": "N-1",
            "processor": "coproc",
            "target_version": "1.5",
        }

    @pytest.mark.asyncio
    async def test_unrelated_rollout_events_filtered_out(self) -> None:
        """Events belonging to other rollouts must not leak into the response."""
        event_log = EventLog(max_events=100)
        event_log.record("rollout-A", "rollout_created", actor="api")
        event_log.record("rollout-B", "rollout_created", actor="api")
        event_log.record("rollout-A", "rollout_paused", actor="api")

        coordinator = _coordinator(event_log)
        responses_a = await coordinator.get_rollout_events("rollout-A")
        responses_b = await coordinator.get_rollout_events("rollout-B")

        assert [r.id for r in responses_a] == [0, 2]
        assert [r.id for r in responses_b] == [1]
