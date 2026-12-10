# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Smoke tests for DeviceEventResponse / CommandResponse serialization."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.observability.schemas.command_response import (
    CommandProgress,
    CommandResponse,
)
from src.core.observability.schemas.device_event_response import (
    DeviceEventResponse,
)
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
    EventKind,
    Outcome,
)
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)

pytestmark = pytest.mark.unit


class TestDeviceEventResponse:
    def test_serializes_to_camel_case(self) -> None:
        response = DeviceEventResponse(
            event_id=str(uuid4()),
            timestamp=datetime.now(UTC),
            device_id="AA:BB:CC:DD:EE:FF",
            event_kind=EventKind.COMMAND_ISSUED,
            feature_set="envsns",
            property_name="temp_high",
            value=45.0,
            previous_value=None,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            source_actor="alice",
            request_id="cmd:abc-123",
            outcome=Outcome.PENDING,
            message=None,
        )
        data = response.model_dump(by_alias=True)
        # camelCase aliases are emitted for snake_case attributes.
        assert "eventId" in data
        assert "deviceId" in data
        assert "eventKind" in data
        assert "sourceKind" in data
        assert "sourceSubsystem" in data
        assert "previousValue" in data
        assert "sourceActor" in data
        assert "requestId" in data
        assert "featureSet" in data
        assert "propertyName" in data
        # Snake-case keys should NOT be in the serialized output.
        assert "event_id" not in data
        assert "source_kind" not in data

    def test_optional_fields_default_to_none(self) -> None:
        """Only the truly-required fields need to be passed in."""
        response = DeviceEventResponse(
            event_id=str(uuid4()),
            timestamp=datetime.now(UTC),
            device_id="AA:BB",
            event_kind=EventKind.PROPERTY_OFFLINE_QUEUED,
            source_kind=SourceKind.SYSTEM,
            source_subsystem=SourceSubsystem.MFOTA,
            outcome=Outcome.OFFLINE,
        )
        assert response.feature_set is None
        assert response.property_name is None
        assert response.value is None
        assert response.previous_value is None
        assert response.source_actor is None
        assert response.request_id is None
        assert response.message is None


class TestCommandResponse:
    def test_serializes_to_camel_case(self) -> None:
        response = CommandResponse(
            command_id=str(uuid4()),
            created_at=datetime.now(UTC),
            finished_at=None,
            kind=CommandKind.FLEET_SET_PROPERTIES,
            source_kind=SourceKind.SYSTEM,
            source_subsystem=SourceSubsystem.BULK_JOB_ORCHESTRATOR,
            source_actor=None,
            target_set=["AA:BB", "CC:DD"],
            parameters={"envsns": {"sample_interval": 60}},
            status=CommandStatus.IN_PROGRESS,
            cancellation_contract=CancellationContract.SOFT_TICK,
            message=None,
            progress=CommandProgress(
                total=2,
                pending=0,
                in_flight=2,
                synced=0,
                failed=0,
                offline=0,
            ),
        )
        data = response.model_dump(by_alias=True)
        assert "commandId" in data
        assert "createdAt" in data
        assert "finishedAt" in data
        assert "sourceKind" in data
        assert "sourceSubsystem" in data
        assert "targetSet" in data
        assert "cancellationContract" in data
        assert data["targetSet"] == ["AA:BB", "CC:DD"]
        # Nested CommandProgress also uses camelCase.
        assert "inFlight" in data["progress"]

    def test_progress_is_optional(self) -> None:
        """Unit (single-device) commands omit the progress rollup."""
        response = CommandResponse(
            command_id=str(uuid4()),
            created_at=datetime.now(UTC),
            kind=CommandKind.IDENTIFY,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.IDENTIFY,
            target_set=["AA:BB"],
            parameters={},
            status=CommandStatus.COMPLETED,
            cancellation_contract=CancellationContract.NONE,
        )
        assert response.progress is None
        assert response.finished_at is None
