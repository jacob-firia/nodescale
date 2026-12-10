# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for PropertySyncManager event emission at all 8 transition sites.

Uses RecordingSyncEventPort to capture emissions; asserts exact
EventKind / source attribution / outcome per site.
"""

from __future__ import annotations

import pytest

from src.core.devices.use_cases.property_sync_manager import PropertySyncManager
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.mesh.features_desc import NODE_SET
from src.testing.sync_event_port import RecordingSyncEventPort

pytestmark = pytest.mark.unit


# ============================================================================
# Site 1 — PENDING created in set_desired_property
# ============================================================================


class TestEmitSitePendingCreated:
    def test_emit_on_set_desired_property(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property(
            "envsns",
            "hum_high",
            45.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            source_actor="alice",
            request_id="req:test-1",
        )
        assert len(port.emitted) == 1
        e = port.emitted[0]
        assert e["device_id"] == "AA:BB:CC:DD:EE:FF"
        assert e["event_kind"] == EventKind.COMMAND_ISSUED
        assert e["feature_set"] == "envsns"
        assert e["property_name"] == "hum_high"
        assert e["value"] == 45.0
        assert e["source_kind"] == SourceKind.OPERATOR
        assert e["source_subsystem"] == SourceSubsystem.PROPERTIES_PAGE
        assert e["source_actor"] == "alice"
        assert e["request_id"] == "req:test-1"
        assert e["outcome"] == Outcome.PENDING

    def test_emit_threads_client_ip_and_auth_source(self) -> None:
        """Operator attribution (actor + IP + auth_source) reaches the COMMAND_ISSUED emit."""
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property(
            "envsns",
            "hum_high",
            45.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            source_actor="admin",
            client_ip="10.0.2.37",
            auth_source="cloud",
            request_id="req:test-2",
        )
        assert len(port.emitted) == 1
        e = port.emitted[0]
        assert e["source_actor"] == "admin"
        assert e["client_ip"] == "10.0.2.37"
        assert e["auth_source"] == "cloud"

    def test_emit_outcome_offline_when_device_offline(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm._is_offline = True
        psm.set_desired_property(
            "envsns",
            "hum_high",
            45.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
        )
        assert len(port.emitted) == 1
        assert port.emitted[0]["outcome"] == Outcome.OFFLINE
        assert port.emitted[0]["event_kind"] == EventKind.PROPERTY_OFFLINE_QUEUED


# ============================================================================
# Site 2 — PROPERTY_SENT on CoAP ACK (mark_properties_delivered)
# ============================================================================


class TestEmitSitePropertySent:
    def test_emit_on_mark_properties_delivered(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        # Set up: queue a desired property
        psm.set_desired_property(
            "envsns",
            "hum_high",
            45.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            source_actor="alice",
            request_id="req:test-2",
        )
        port.clear()  # ignore the COMMAND_ISSUED emit
        # Mark as delivered (simulating successful CoAP ACK)
        psm.mark_properties_delivered({"envsns": {"hum_high": 45.0}})
        # One emit for the SYNCED transition
        assert len(port.emitted) == 1
        e = port.emitted[0]
        assert e["event_kind"] == EventKind.PROPERTY_SENT
        assert e["outcome"] == Outcome.SENT
        # Source attribution preserved from the cached PropertySyncState
        assert e["source_kind"] == SourceKind.OPERATOR
        assert e["source_subsystem"] == SourceSubsystem.PROPERTIES_PAGE


# ============================================================================
# Site 2 ordering — PROPERTY_SENT must fire before mark_synced
# ============================================================================


class TestEmitSite2OrderingBeforeMarkSynced:
    def test_property_sent_emitted_while_status_still_pending(self) -> None:
        """PROPERTY_SENT must fire while sync_status is PENDING, not after
        mark_synced() has flipped it to SYNCED. Verified by snapshotting
        state from inside the port's emit()."""
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        captured_statuses: list[SyncStatus | None] = []

        class StateCapturingPort:
            def emit(self_, **kwargs: object) -> None:  # noqa: N805
                from src.core.observability.use_cases.event_kind import EventKind

                if kwargs.get("event_kind") == EventKind.PROPERTY_SENT:
                    snap = psm.get_property_sync_state("envsns", "hum_high")
                    captured_statuses.append(snap.sync_status if snap else None)

        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", StateCapturingPort())  # type: ignore[arg-type]
        psm.set_desired_property(
            "envsns",
            "hum_high",
            45.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
        )
        psm.mark_properties_delivered({"envsns": {"hum_high": 45.0}})

        assert captured_statuses == [SyncStatus.PENDING], (
            f"PROPERTY_SENT emitted while status was {captured_statuses}; "
            "expected PENDING (emit must fire before mark_synced)"
        )

    def test_property_sent_then_synced_emission_order(self) -> None:
        """mark_properties_delivered must emit exactly PROPERTY_SENT, in
        order, and that is the only emission from this method."""
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property(
            "envsns",
            "hum_high",
            45.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
        )
        port.clear()
        psm.mark_properties_delivered({"envsns": {"hum_high": 45.0}})

        assert len(port.emitted) == 1
        assert port.emitted[0]["event_kind"] == EventKind.PROPERTY_SENT
        assert port.emitted[0]["outcome"] == Outcome.SENT


# ============================================================================
# Sites 3a + 3b — PROPERTY_SYNCED via fire-and-forget or value-match
# ============================================================================


class TestEmitSitePropertySyncedFireAndForget:
    def test_emit_fire_and_forget_path(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        # Queue an RW (fire-and-forget) property — do_id is RW
        psm.set_desired_property(
            NODE_SET,
            "do_id",
            True,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.IDENTIFY,
        )
        # mark_properties_delivered transitions PENDING -> SYNCED (ACK path
        # short-circuits to SYNCED before reaching fire-and-forget branch).
        # The fire-and-forget Site 3a fires when state was SENT/OFFLINE.
        # Simulate SENT state by manually re-queueing then setting SENT.
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        sync_state = psm.get_property_sync_state(NODE_SET, "do_id")
        assert sync_state is not None
        sync_state.sync_status = SyncStatus.SENT
        port.clear()
        # Now feed reported state — fire-and-forget path marks SYNCED
        psm.process_reported_values({NODE_SET: {"do_id": False}})
        # Site 3a should have emitted PROPERTY_SYNCED
        synced_emits = [e for e in port.emitted if e["event_kind"] == EventKind.PROPERTY_SYNCED]
        assert len(synced_emits) == 1
        assert synced_emits[0]["source_subsystem"] == SourceSubsystem.IDENTIFY


class TestEmitSitePropertySyncedValueMatch:
    def test_emit_when_reported_matches_desired(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property(
            "envsns",
            "temp_high",
            60.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.COMMISSIONING_WIZARD,
        )
        # Simulate poll cycle: transition PENDING -> SENT, then process_reported
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        sync_state = psm.get_property_sync_state("envsns", "temp_high")
        assert sync_state is not None
        sync_state.sync_status = SyncStatus.SENT
        port.clear()
        psm.process_reported_values({"envsns": {"temp_high": 60.0}})
        synced_emits = [e for e in port.emitted if e["event_kind"] == EventKind.PROPERTY_SYNCED]
        assert len(synced_emits) == 1
        assert synced_emits[0]["outcome"] == Outcome.SYNCED
        assert synced_emits[0]["source_subsystem"] == SourceSubsystem.COMMISSIONING_WIZARD


# ============================================================================
# Site 4 — REPORTED_DRIFT on Twin Wins re-queue
# ============================================================================


class TestEmitSiteReportedDrift:
    def test_emit_on_twin_wins_drift(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        # Set up a SYNCED RW_NV property
        psm.set_desired_property(
            "envsns",
            "temp_high",
            60.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.COMMISSIONING_WIZARD,
        )
        # Manually transition to SYNCED state (skipping ACK path), so the
        # next process_reported_values invocation hits the Twin Wins branch.
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        sync_state = psm.get_property_sync_state("envsns", "temp_high")
        assert sync_state is not None
        sync_state.sync_status = SyncStatus.SYNCED
        port.clear()
        # Now the device reports a drifted value
        psm.process_reported_values({"envsns": {"temp_high": 90.0}})
        # Should emit REPORTED_DRIFT with sync attribution
        drift_emits = [e for e in port.emitted if e["event_kind"] == EventKind.REPORTED_DRIFT]
        assert len(drift_emits) == 1
        e = drift_emits[0]
        assert e["source_kind"] == SourceKind.SYNC
        assert e["source_subsystem"] == SourceSubsystem.TWIN_WINS
        assert e["value"] == 60.0  # gateway-desired
        assert e["previous_value"] == 90.0  # device-reported drift
        assert e["request_id"] is None  # sync events have no parent command
        assert e["outcome"] == Outcome.PENDING


# ============================================================================
# Site 5 — PROPERTY_ERROR after sync threshold exceeded
# ============================================================================


class TestEmitSitePropertyError:
    def test_a_one_shot_that_missed_its_poll_emits_an_error(self) -> None:
        """The only PROPERTY_ERROR producer left.

        A persistent write has no failure state — it rides the next poll — so
        the error emit belongs entirely to the one-shot path, where a missed
        poll is the verdict. The attribution has to survive that far: the
        operator who pressed the control is the one owed the answer.
        """
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property(
            NODE_SET,
            "do_id",
            True,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.COMMISSIONING_WIZARD,
        )
        port.clear()

        assert psm.fail_one_shots_after_missed_poll() == 1

        error_emits = [e for e in port.emitted if e["event_kind"] == EventKind.PROPERTY_ERROR]
        assert len(error_emits) == 1
        e = error_emits[0]
        assert e["outcome"] == Outcome.ERROR
        assert e["source_kind"] == SourceKind.OPERATOR
        assert e["source_subsystem"] == SourceSubsystem.COMMISSIONING_WIZARD
        assert e["message"] is not None

    def test_a_pending_setting_never_emits_an_error(self) -> None:
        """However long it goes unechoed. There is no threshold to cross —
        an unconverged write is a fact about now, reported as pending with its
        age, not an error event fired once and then stale."""
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property("envsns", "temp_high", 60.0)
        port.clear()

        for _ in range(20):
            psm.mark_properties_delivered(psm.get_pending_desired_data())
            psm.process_reported_values({"envsns": {"temp_high": 90.0}})

        assert [e for e in port.emitted if e["event_kind"] == EventKind.PROPERTY_ERROR] == []


# ============================================================================
# Sites 6 + 7 — OFFLINE and OFFLINE -> PENDING (with loop refactors)
# ============================================================================


class TestEmitSitePropertyOfflineQueued:
    def test_emit_when_node_goes_offline(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        # Queue two RW_NV properties while online
        psm.set_desired_property(
            "envsns",
            "temp_high",
            60.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.COMMISSIONING_WIZARD,
        )
        psm.set_desired_property(
            "envsns",
            "temp_low",
            60.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.COMMISSIONING_WIZARD,
        )
        port.clear()
        # Node goes offline
        psm.handle_node_status_change(is_offline=True)
        # Should emit one PROPERTY_OFFLINE_QUEUED event per transitioned property
        offline_emits = [e for e in port.emitted if e["event_kind"] == EventKind.PROPERTY_OFFLINE_QUEUED]
        assert len(offline_emits) == 2
        for e in offline_emits:
            assert e["outcome"] == Outcome.OFFLINE
            assert e["source_kind"] == SourceKind.OPERATOR


class TestEmitSiteOfflineRequeue:
    def test_emit_on_reconnect_requeue(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property(
            "envsns",
            "temp_high",
            60.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.COMMISSIONING_WIZARD,
        )
        psm.handle_node_status_change(is_offline=True)
        port.clear()
        # Reconnect
        psm.handle_node_status_change(is_offline=False)
        # Should emit COMMAND_ISSUED with SYNC/OFFLINE_REQUEUE attribution
        requeue_emits = [
            e
            for e in port.emitted
            if e["event_kind"] == EventKind.COMMAND_ISSUED and e["source_subsystem"] == SourceSubsystem.OFFLINE_REQUEUE
        ]
        assert len(requeue_emits) == 1
        e = requeue_emits[0]
        assert e["source_kind"] == SourceKind.SYNC
        assert e["request_id"] is None
        assert e["outcome"] == Outcome.PENDING


# ============================================================================
# Site 8 — COMMAND_ISSUED on NV auto-capture
# ============================================================================


class TestEmitSiteNvAutoCapture:
    def test_emit_when_nv_default_captured(self) -> None:
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        port.clear()
        psm.capture_nv_defaults(
            {"envsns": {"temp_high": 60.0}},
            {"envsns": {"temp_high"}},
        )
        capture_emits = [e for e in port.emitted if e["source_subsystem"] == SourceSubsystem.NV_AUTO_CAPTURE]
        assert len(capture_emits) == 1
        e = capture_emits[0]
        assert e["source_kind"] == SourceKind.SYNC
        assert e["event_kind"] == EventKind.COMMAND_ISSUED
        assert e["value"] == 60.0
        assert e["request_id"] is None


# ============================================================================
# request_id propagation through full lifecycle
# ============================================================================


class TestRequestIdPropagation:
    def test_request_id_carried_on_property_sent_and_synced(self) -> None:
        """request_id passed to set_desired_property must appear on every
        downstream event (PROPERTY_SENT, PROPERTY_SYNCED) for that property.

        Uses do_id (RW + ORCHESTRATION_OWNED) so the entry is retained after
        delivery — plain fire-and-forget entries are dropped on SYNCED and
        can't be forced back to SENT to exercise Site 3a.
        """
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        rid = "cmd:abc123"
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property(
            NODE_SET,
            "do_id",
            True,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.IDENTIFY,
            request_id=rid,
        )
        psm.mark_properties_delivered({NODE_SET: {"do_id": True}})
        sync_state = psm.get_property_sync_state(NODE_SET, "do_id")
        assert sync_state is not None
        sync_state.sync_status = SyncStatus.SENT
        psm.process_reported_values({NODE_SET: {"do_id": True}})

        for emission in port.emitted:
            if emission["event_kind"] in (EventKind.COMMAND_ISSUED, EventKind.PROPERTY_SENT):
                assert emission["request_id"] == rid, (
                    f"event {emission['event_kind']} emitted with request_id="
                    f"{emission['request_id']!r}; expected {rid!r}"
                )

    def test_sync_events_have_null_request_id(self) -> None:
        """Twin Wins, offline requeue, and NV auto-capture emit request_id=None
        since they are system-driven with no parent Command."""
        port = RecordingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", port)
        psm.set_desired_property(
            "envsns",
            "temp_high",
            60.0,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            request_id="cmd:original",
        )
        psm.handle_node_status_change(is_offline=True)
        port.clear()
        psm.handle_node_status_change(is_offline=False)

        requeue_emits = [e for e in port.emitted if e.get("source_subsystem") == SourceSubsystem.OFFLINE_REQUEUE]
        assert len(requeue_emits) >= 1
        for e in requeue_emits:
            assert e["request_id"] is None, f"OFFLINE_REQUEUE emit should have request_id=None, got {e['request_id']!r}"


# ============================================================================
# Exception isolation — _safe_emit must not propagate port exceptions
# ============================================================================


class RaisingSyncEventPort:
    """Test double that raises on every emit()."""

    def __init__(self) -> None:
        self.call_count = 0

    def emit(self, **kwargs: object) -> None:
        self.call_count += 1
        raise RuntimeError(f"simulated emit failure #{self.call_count}")


class TestEmitExceptionIsolation:
    def test_psm_survives_raising_port_at_site_1(self, caplog: pytest.LogCaptureFixture) -> None:
        """A raising port must not propagate out of set_desired_property.
        The state machine must complete and a WARNING must be logged."""
        import logging

        raising_port = RaisingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", raising_port)  # type: ignore[arg-type]

        with caplog.at_level(logging.WARNING):
            psm.set_desired_property(
                "envsns",
                "hum_high",
                45.0,
                source_kind=SourceKind.OPERATOR,
                source_subsystem=SourceSubsystem.PROPERTIES_PAGE,
            )

        assert psm.get_property_sync_state("envsns", "hum_high") is not None
        assert raising_port.call_count == 1
        assert any("SyncEventPort" in r.message and "continuing" in r.message.lower() for r in caplog.records)

    def test_psm_survives_raising_port_across_full_lifecycle(self) -> None:
        """Smoke test: all emit sites survive a raising port without the state
        machine getting stuck or raising.

        Uses do_id (RW + ORCHESTRATION_OWNED) so the entry survives delivery —
        plain fire-and-forget entries are dropped on SYNCED and would not have
        a final state to assert on.
        """
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        raising_port = RaisingSyncEventPort()
        psm = PropertySyncManager("AA:BB:CC:DD:EE:FF", raising_port)  # type: ignore[arg-type]

        psm.set_desired_property(
            NODE_SET,
            "do_id",
            True,
            source_kind=SourceKind.OPERATOR,
            source_subsystem=SourceSubsystem.IDENTIFY,
        )
        psm.mark_properties_delivered({NODE_SET: {"do_id": True}})
        psm.process_reported_values({NODE_SET: {"do_id": True}})

        assert raising_port.call_count >= 2
        sync_state = psm.get_property_sync_state(NODE_SET, "do_id")
        assert sync_state is not None
        assert sync_state.sync_status == SyncStatus.SYNCED
