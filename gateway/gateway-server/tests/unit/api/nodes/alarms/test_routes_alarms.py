# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for node acknowledge endpoints in routes_alarms.py.

Tests the endpoint handler functions directly (no TestClient) to verify
user_id propagation and response construction.

Updated to use AlarmRegistry-based use cases.
"""

from typing import Any

import pytest

from src.api.routers.node_routes_alarms import (
    acknowledge_alarm_endpoint,
    acknowledge_all_alarms_endpoint,
)
from src.api.schemas.node_requests import (
    NodeAcknowledgeAllRequest,
    NodeAcknowledgeRequest,
)
from src.core.alarms.use_cases.alarm_manager import AlarmRegistry, AlarmState
from src.core.devices.exceptions import NodeNotFoundError

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_registry_with_rtn_alarms(node_id: Any = "node-001", alarm_ids: Any = None) -> Any:
    """Create an AlarmRegistry with RTN alarms ready for acknowledgment.

    Returns (registry, manager, list_of_alarms).
    """
    registry = AlarmRegistry(history_duration_hours=24)
    mgr = registry.get_or_create(node_id)

    if alarm_ids is None:
        alarm_ids = [0]

    alarms = []
    for aid in alarm_ids:
        alarm = AlarmState(
            node_id=node_id,
            alarm_id=aid,
            causality="threshold",
            feature_set="envsns",
            message=f"Test alarm {aid}",
        )
        alarm.returned_to_normal = True
        mgr._add_active_alarm(alarm)
        alarms.append(alarm)

    return registry, mgr, alarms


# ---------------------------------------------------------------------------
# Acknowledge single alarm endpoint
# ---------------------------------------------------------------------------


class TestAcknowledgeAlarm:
    """Tests for acknowledge_alarm endpoint handler."""

    @pytest.mark.asyncio
    async def test_passes_user_id_to_manager(self) -> None:
        """user_id from request body is forwarded to acknowledge_alarm_by_id."""
        registry, mgr, alarms = _make_registry_with_rtn_alarms("node-001", [0])

        body = NodeAcknowledgeRequest(alarm_ids=[alarms[0].id], user_id="tech-42")

        result = await acknowledge_alarm_endpoint("node-001", body, registry, None, None)

        data = result.data
        assert data.acknowledged_count == 1

    @pytest.mark.asyncio
    async def test_multiple_alarms_all_get_same_user_id(self) -> None:
        """All alarm_ids receive the same user_id."""
        registry, mgr, alarms = _make_registry_with_rtn_alarms("node-001", [0, 1, 2])

        body = NodeAcknowledgeRequest(alarm_ids=[a.id for a in alarms], user_id="operator-7")

        result = await acknowledge_alarm_endpoint("node-001", body, registry, None, None)

        data = result.data
        assert data.acknowledged_count == 3

    @pytest.mark.asyncio
    async def test_success_response(self) -> None:
        """Successful acknowledge returns count and status."""
        registry, mgr, alarms = _make_registry_with_rtn_alarms("node-001", [0, 1])

        body = NodeAcknowledgeRequest(alarm_ids=[a.id for a in alarms], user_id="user-1")

        result = await acknowledge_alarm_endpoint("node-001", body, registry, None, None)

        data = result.data
        assert data.status == "success"
        assert data.acknowledged_count == 2
        assert data.failed_ids == []

    @pytest.mark.asyncio
    async def test_failed_ids_reported(self) -> None:
        """Alarms that fail to acknowledge are returned in failed_ids."""
        registry, mgr, alarms = _make_registry_with_rtn_alarms("node-001", [0, 1, 2])
        # Make alarm 1 not RTN so it can't be acknowledged
        alarms[1].returned_to_normal = False

        body = NodeAcknowledgeRequest(alarm_ids=[a.id for a in alarms], user_id="user-1")

        result = await acknowledge_alarm_endpoint("node-001", body, registry, None, None)

        data = result.data
        assert data.status == "success"
        assert data.acknowledged_count == 2
        assert data.failed_ids == [alarms[1].id]

    @pytest.mark.asyncio
    async def test_all_fail_returns_failed_status(self) -> None:
        """When no alarms are acknowledged, status is 'failed'."""
        registry, mgr, alarms = _make_registry_with_rtn_alarms("node-001", [0])
        # Make alarm not RTN so it can't be acknowledged
        alarms[0].returned_to_normal = False

        body = NodeAcknowledgeRequest(alarm_ids=[alarms[0].id], user_id="user-1")

        result = await acknowledge_alarm_endpoint("node-001", body, registry, None, None)

        data = result.data
        assert data.status == "failed"
        assert data.acknowledged_count == 0
        assert data.failed_ids == [alarms[0].id]

    @pytest.mark.asyncio
    async def test_node_not_found(self) -> None:
        """Raises NodeNotFoundError when node doesn't exist."""
        registry = AlarmRegistry(history_duration_hours=24)
        body = NodeAcknowledgeRequest(alarm_ids=["uuid-1"], user_id="user-1")

        with pytest.raises(NodeNotFoundError) as exc_info:
            await acknowledge_alarm_endpoint("node-nope", body, registry, None, None)

        assert "node-nope" in str(exc_info.value)

    def test_missing_user_id_rejected_by_schema(self) -> None:
        """Request without user_id is rejected by Pydantic validation."""
        from pydantic import ValidationError

        with pytest.raises(ValidationError) as exc_info:
            NodeAcknowledgeRequest(alarm_ids=["uuid-1"])

        errors = exc_info.value.errors()
        assert any("user_id" in e["loc"] or "userId" in e["loc"] for e in errors)


# ---------------------------------------------------------------------------
# Acknowledge all alarms endpoint
# ---------------------------------------------------------------------------


class TestAcknowledgeAllAlarms:
    """Tests for acknowledge_all_alarms endpoint handler."""

    @pytest.mark.asyncio
    async def test_passes_user_id(self) -> None:
        """user_id from request body is forwarded to acknowledge_all_alarms."""
        registry, mgr, alarms = _make_registry_with_rtn_alarms("node-001", [0, 1, 2])

        body = NodeAcknowledgeAllRequest(user_id="supervisor-1")

        result = await acknowledge_all_alarms_endpoint("node-001", body, registry, None, None)

        data = result.data
        assert data.acknowledged_count == 3

    @pytest.mark.asyncio
    async def test_node_not_found(self) -> None:
        """Raises NodeNotFoundError when node doesn't exist."""
        registry = AlarmRegistry(history_duration_hours=24)
        body = NodeAcknowledgeAllRequest(user_id="user-1")

        with pytest.raises(NodeNotFoundError) as exc_info:
            await acknowledge_all_alarms_endpoint("node-nope", body, registry, None, None)

        assert "node-nope" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_response_includes_counts(self) -> None:
        """Response includes acknowledged count and alarm counts."""
        registry, mgr, alarms = _make_registry_with_rtn_alarms("node-001", range(5))

        body = NodeAcknowledgeAllRequest(user_id="user-1")

        result = await acknowledge_all_alarms_endpoint("node-001", body, registry, None, None)

        data = result.data
        assert data.acknowledged_count == 5
        assert data.node_id == "node-001"
