# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the DeviceEvent dataclass."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from src.core.observability.use_cases.device_event import DeviceEvent
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)

pytestmark = pytest.mark.unit


def _make_event(**overrides: object) -> DeviceEvent:
    defaults: dict[str, object] = {
        "event_id": uuid4(),
        "timestamp": datetime(2026, 5, 12, 14, 0, 0, tzinfo=UTC),
        "device_id": "AA:BB:CC:DD:EE:FF",
        "event_kind": EventKind.COMMAND_ISSUED,
        "feature_set": "envsns",
        "property_name": "sample_interval",
        "value": 60,
        "previous_value": 30,
        "source_kind": SourceKind.OPERATOR,
        "source_subsystem": SourceSubsystem.FLEET_WIZARD,
        "source_actor": "alice",
        "request_id": "cmd:abc-123",
        "outcome": Outcome.PENDING,
        "message": None,
    }
    defaults.update(overrides)
    return DeviceEvent(**defaults)  # type: ignore[arg-type]


class TestDeviceEvent:
    def test_required_fields_present(self) -> None:
        e = _make_event()
        assert e.device_id == "AA:BB:CC:DD:EE:FF"
        assert e.event_kind == EventKind.COMMAND_ISSUED
        assert e.source_kind == SourceKind.OPERATOR

    def test_event_id_is_uuid(self) -> None:
        e = _make_event()
        assert isinstance(e.event_id, UUID)

    def test_frozen(self) -> None:
        e = _make_event()
        with pytest.raises((AttributeError, TypeError)):
            e.outcome = Outcome.SYNCED  # type: ignore[misc]

    def test_optional_fields_nullable(self) -> None:
        e = _make_event(
            feature_set=None,
            property_name=None,
            previous_value=None,
            source_actor=None,
            request_id=None,
            message=None,
        )
        assert e.feature_set is None
        assert e.property_name is None
        assert e.request_id is None

    def test_an_event_may_name_a_property_without_a_feature_set(self) -> None:
        # A gateway-wide word, such as the advertised status word, belongs to no feature set
        e = _make_event(
            event_kind=EventKind.REPORTED_CHANGE,
            feature_set=None,
            property_name="status_word",
            source_kind=SourceKind.SYSTEM,
            source_subsystem=SourceSubsystem.MFOTA,
            source_actor=None,
            outcome=Outcome.OBSERVED,
        )
        assert e.event_kind == EventKind.REPORTED_CHANGE
        assert e.feature_set is None
        assert e.property_name == "status_word"

    def test_twin_wins_drift_has_no_request_id(self) -> None:
        e = _make_event(
            event_kind=EventKind.REPORTED_DRIFT,
            source_kind=SourceKind.SYNC,
            source_subsystem=SourceSubsystem.TWIN_WINS,
            source_actor=None,
            request_id=None,
        )
        assert e.request_id is None
