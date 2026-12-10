# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for SourceKind and SourceSubsystem enums."""

from __future__ import annotations

import pytest

from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)

pytestmark = pytest.mark.unit


class TestSourceKind:
    def test_four_kinds_defined(self) -> None:
        assert SourceKind.OPERATOR.value == "operator"
        assert SourceKind.SYSTEM.value == "system"
        assert SourceKind.SYNC.value == "sync"
        assert SourceKind.EXTERNAL.value == "external"

    def test_is_str_subclass(self) -> None:
        # str-Enum so it serializes natively to JSON
        assert isinstance(SourceKind.OPERATOR, str)

    def test_enum_values_unique(self) -> None:
        values = {k.value for k in SourceKind}
        assert len(values) == len(list(SourceKind))


class TestSourceSubsystem:
    def test_operator_subsystems_use_operator_prefix(self) -> None:
        assert SourceSubsystem.PROPERTIES_PAGE.value == "operator.properties_page"
        assert SourceSubsystem.FLEET_WIZARD.value == "operator.fleet_wizard"
        assert SourceSubsystem.ALARM_ACK.value == "operator.alarm_ack"
        assert SourceSubsystem.WISUN_CARD.value == "operator.wisun_card"

    def test_system_subsystems_use_system_prefix(self) -> None:
        assert SourceSubsystem.MFOTA.value == "system.mfota"
        assert SourceSubsystem.FIRMWARE_ROLLOUT.value == "system.firmware_rollout"
        assert SourceSubsystem.BULK_JOB_ORCHESTRATOR.value == "system.bulk_job_orchestrator"

    def test_sync_subsystems_use_sync_prefix(self) -> None:
        assert SourceSubsystem.TWIN_WINS.value == "sync.twin_wins"
        assert SourceSubsystem.NV_REPLAY_RECONNECT.value == "sync.nv_replay_reconnect"
        assert SourceSubsystem.NV_AUTO_CAPTURE.value == "sync.nv_auto_capture"
        assert SourceSubsystem.OFFLINE_REQUEUE.value == "sync.offline_requeue"

    def test_is_str_subclass(self) -> None:
        assert isinstance(SourceSubsystem.PROPERTIES_PAGE, str)

    def test_all_values_unique(self) -> None:
        values = {s.value for s in SourceSubsystem}
        assert len(values) == len(list(SourceSubsystem))
