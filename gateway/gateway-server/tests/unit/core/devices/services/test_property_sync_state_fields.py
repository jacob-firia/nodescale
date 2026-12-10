# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for ``PropertySyncState.undo_value``.

Undo is an ordinary write of the value the device was running before the
operator's target was accepted. That value has to be held somewhere, because by
the time an operator reaches for Undo the device may already have converged on
the new one — "what it was before I touched it" is no longer derivable from
anything live.

A write is re-sent on every poll until it is echoed, so the state carries no
attempt count and no retry deadline; ``undo_value`` is its one field beyond the
sync status.
"""

import pytest

from src.core.devices.use_cases.commands.commands_domain import (
    PropertySyncState,
    SyncStatus,
)
from src.mesh.feature_encoder import PropAccess


def _state(status: SyncStatus = SyncStatus.PENDING, **kwargs: object) -> PropertySyncState:
    return PropertySyncState(
        desired=1,
        sync_status=status,
        access=PropAccess.RW_NV,
        **kwargs,  # type: ignore[arg-type]
    )


@pytest.mark.unit
class TestUndoValue:
    def test_it_defaults_to_none(self) -> None:
        assert _state().undo_value is None

    def test_it_can_be_set_at_construction(self) -> None:
        """The write path captures the pre-write reported value at acceptance."""
        assert _state(undo_value=0).undo_value == 0

    def test_none_means_nothing_to_undo_to(self) -> None:
        """A property the device has never reported has no prior value.

        "Never reported" and "nothing to undo to" are deliberately the same
        state: an Undo to a value the device never held is not an undo.
        """
        assert _state(undo_value=None).undo_value is None

    def test_a_falsy_prior_value_is_still_a_prior_value(self) -> None:
        """The guard is ``is None``, not truthiness — 0 and False are values an
        operator can legitimately want back."""
        assert _state(undo_value=0).undo_value == 0
        assert _state(undo_value=False).undo_value is False

    def test_to_dict_exposes_it_in_camel_case(self) -> None:
        d = _state(undo_value=0).to_dict()
        assert "undoValue" in d
        assert d["undoValue"] == 0

    def test_it_is_cleared_when_the_write_converges(self) -> None:
        """Undo belongs to the pending episode and must not outlive it.

        Once the device confirms the new value the change is finished; offering
        "put it back" past that point presents an ordinary new write as an undo
        of something already complete.
        """
        state = _state(undo_value=0)
        state.mark_synced()
        assert state.undo_value is None

    def test_it_survives_the_device_going_offline(self) -> None:
        """The write is still standing, so its undo seed is still meaningful."""
        state = _state(undo_value=0)
        state.mark_offline()
        assert state.sync_status == SyncStatus.OFFLINE
        assert state.undo_value == 0

    def test_it_survives_a_failed_one_shot(self) -> None:
        """A one-shot that failed did not change anything, but the operator can
        still be shown what the value was."""
        state = _state(undo_value=0)
        state.mark_error("not delivered")
        assert state.undo_value == 0


@pytest.mark.unit
class TestMarkOffline:
    def test_pending_transitions_to_offline(self) -> None:
        state = _state(SyncStatus.PENDING)
        state.mark_offline()
        assert state.sync_status == SyncStatus.OFFLINE

    def test_synced_is_untouched(self) -> None:
        state = _state(SyncStatus.SYNCED)
        state.mark_offline()
        assert state.sync_status == SyncStatus.SYNCED
