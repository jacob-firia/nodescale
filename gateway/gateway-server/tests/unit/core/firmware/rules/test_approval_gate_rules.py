# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Truth table for the awaiting-approval / holding-since derivation."""

from datetime import UTC, datetime

from src.core.firmware.rules import derive_awaiting_approval, derive_holding_since

T0 = datetime(2026, 8, 17, 16, 39, 9, tzinfo=UTC)
T1 = datetime(2026, 8, 17, 16, 40, 9, tzinfo=UTC)


class TestDeriveAwaitingApproval:
    def test_completed_canary_mid_pipeline_is_holding(self) -> None:
        assert (
            derive_awaiting_approval(
                rollout_status="active",
                current_stage=0,
                total_stages=3,
                current_stage_complete=True,
            )
            is True
        )

    def test_stage_still_running_is_not_holding(self) -> None:
        assert (
            derive_awaiting_approval(
                rollout_status="active",
                current_stage=0,
                total_stages=3,
                current_stage_complete=False,
            )
            is False
        )

    def test_last_stage_has_no_gate_beyond_it(self) -> None:
        assert (
            derive_awaiting_approval(
                rollout_status="active",
                current_stage=2,
                total_stages=3,
                current_stage_complete=True,
            )
            is False
        )

    def test_single_stage_rollout_never_holds(self) -> None:
        assert (
            derive_awaiting_approval(
                rollout_status="active",
                current_stage=0,
                total_stages=1,
                current_stage_complete=True,
            )
            is False
        )

    def test_non_active_statuses_never_hold(self) -> None:
        for status in ("pending", "paused", "completed", "failed", "cancelled"):
            assert (
                derive_awaiting_approval(
                    rollout_status=status,
                    current_stage=0,
                    total_stages=3,
                    current_stage_complete=True,
                )
                is False
            ), status


class TestDeriveHoldingSince:
    def test_prefers_the_stage_completion_timestamp(self) -> None:
        assert (
            derive_holding_since(
                awaiting_approval=True,
                stage_completed_at=T0,
                device_completion_times=[T1],
            )
            == T0
        )

    def test_falls_back_to_latest_processor_completion(self) -> None:
        assert (
            derive_holding_since(
                awaiting_approval=True,
                stage_completed_at=None,
                device_completion_times=[T0, None, T1],
            )
            == T1
        )

    def test_none_when_nothing_recorded_a_completion(self) -> None:
        assert (
            derive_holding_since(
                awaiting_approval=True,
                stage_completed_at=None,
                device_completion_times=[None],
            )
            is None
        )

    def test_none_when_not_holding_even_with_timestamps(self) -> None:
        assert (
            derive_holding_since(
                awaiting_approval=False,
                stage_completed_at=T0,
                device_completion_times=[T1],
            )
            is None
        )
