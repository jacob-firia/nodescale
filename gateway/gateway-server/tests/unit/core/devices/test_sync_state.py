# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for PropertySyncState dataclass."""

import pytest

from src.core.devices.use_cases.commands.commands_domain import PropertySyncState, SyncStatus
from src.mesh.feature_encoder import PropAccess


@pytest.mark.unit
class TestPropertySyncState:
    """Tests for PropertySyncState transitions and serialization."""

    def test_initial_pending(self) -> None:
        """New state defaults to PENDING."""
        state = PropertySyncState(desired=42, sync_status=SyncStatus.PENDING, access=PropAccess.RW_NV)
        assert state.sync_status == SyncStatus.PENDING
        assert state.desired == 42
        assert state.auto_captured is False
        assert state.error_message is None

    def test_mark_synced(self) -> None:
        """mark_synced transitions to SYNCED and clears error."""
        state = PropertySyncState(
            desired=10,
            sync_status=SyncStatus.PENDING,
            access=PropAccess.RW_NV,
            error_message="stale",
        )
        state.mark_synced()
        assert state.sync_status == SyncStatus.SYNCED
        assert state.error_message is None

    def test_mark_synced_drops_the_undo_seed(self) -> None:
        """Undo belongs to the pending episode and must not outlive it.

        Offering "put it back" after the device has confirmed the new value
        would present a second write as an undo of something already finished.
        """
        state = PropertySyncState(
            desired=10,
            sync_status=SyncStatus.PENDING,
            access=PropAccess.RW_NV,
            undo_value=7,
        )
        state.mark_synced()
        assert state.undo_value is None

    def test_the_undo_seed_is_not_called_previous_value(self) -> None:
        """``previous_value`` is the event port's name, and only its name.

        ``SyncEventPort.emit`` already takes a ``previous_value`` kwarg meaning
        something else — the value an event supersedes, carried per emission and
        never persisted. Both would live in ``property_sync_manager.py``, one on
        the state and one in the seven emit calls a few lines apart, so reusing
        the name would put two different meanings within a screen of each other.
        The seed is ``undo_value``; this fails if anyone reintroduces the
        collision.
        """
        state = PropertySyncState(desired=1, sync_status=SyncStatus.PENDING, access=PropAccess.RW_NV)
        assert not hasattr(state, "previous_value")
        assert "previous_value" not in state.to_dict()
        assert "previousValue" not in state.to_dict()

    def test_mark_error(self) -> None:
        """mark_error transitions to ERROR with a message."""
        state = PropertySyncState(desired=0, sync_status=SyncStatus.PENDING, access=PropAccess.RW_NV)
        state.mark_error("RPC failed")
        assert state.sync_status == SyncStatus.ERROR
        assert state.error_message == "RPC failed"

    def test_mark_offline_from_pending(self) -> None:
        """mark_offline transitions PENDING -> OFFLINE."""
        state = PropertySyncState(desired=1, sync_status=SyncStatus.PENDING, access=PropAccess.RW_NV)
        state.mark_offline()
        assert state.sync_status == SyncStatus.OFFLINE

    def test_mark_offline_from_sent(self) -> None:
        """mark_offline transitions SENT -> OFFLINE."""
        state = PropertySyncState(desired=1, sync_status=SyncStatus.SENT, access=PropAccess.RW_NV)
        state.mark_offline()
        assert state.sync_status == SyncStatus.OFFLINE

    def test_mark_offline_skips_synced(self) -> None:
        """mark_offline is a no-op for SYNCED properties."""
        state = PropertySyncState(desired=1, sync_status=SyncStatus.SYNCED, access=PropAccess.RW_NV)
        state.mark_offline()
        assert state.sync_status == SyncStatus.SYNCED

    def test_mark_offline_skips_error(self) -> None:
        """mark_offline is a no-op for ERROR properties."""
        state = PropertySyncState(desired=1, sync_status=SyncStatus.ERROR, access=PropAccess.RW_NV)
        state.mark_offline()
        assert state.sync_status == SyncStatus.ERROR

    def test_to_dict(self) -> None:
        """to_dict returns camelCase keys for frontend."""
        state = PropertySyncState(
            desired=42.0,
            sync_status=SyncStatus.PENDING,
            access=PropAccess.RW_NV,
            auto_captured=True,
            queued_at=1000.0,
            sent_at=1001.0,
            error_message=None,
            undo_value=41.0,
        )
        d = state.to_dict()
        assert d["desired"] == 42.0
        assert d["syncStatus"] == "pending"
        assert d["autoCaptured"] is True
        assert d["queuedAt"] == 1000.0
        assert d["sentAt"] == 1001.0
        assert d["errorMessage"] is None
        assert d["undoValue"] == 41.0
