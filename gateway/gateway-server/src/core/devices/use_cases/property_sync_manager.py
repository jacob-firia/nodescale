# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Commands feature — runtime state managers.

PropertySyncManager (per-device state machine), CommandsManager
(global singleton / factory), and MeshCompatSyncManager (adapter for
the mesh layer's NodeStatusProvider protocol).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.devices.rules.property_stuck import compute_stuck
from src.core.devices.use_cases.commands.commands_domain import (
    ONE_SHOT_UNDELIVERED_MESSAGE,
    ORCHESTRATION_OWNED,
    PropertySyncState,
    SyncStatus,
    get_nv_property_names,
    is_fire_and_forget,
    is_orchestration_owned,
    values_equal,
)
from src.core.devices.use_cases.services.drift_detection_policy import (
    DriftPolicy,
)
from src.core.devices.use_cases.services.drift_detection_policy import (
    policy_for as drift_policy_for,
)
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.core.observability.use_cases.sync_event_port import (
    NoopSyncEventPort,
    SyncEventPort,
)
from src.core.shared.clock import epoch
from src.mesh.feature_encoder import PropAccess
from src.mesh.features_desc import get_registry

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core.devices.ports import ForceReadPort

__all__ = [
    "ORCHESTRATION_OWNED",
    "CommandsManager",
    "MeshCompatSyncManager",
    "PropertySyncManager",
    "PropertySyncState",
    "SyncStatus",
    "get_nv_property_names",
    "values_equal",
]

log = logging.getLogger(__name__)


# =============================================================================
#                         PROPERTY SYNC MANAGER
# =============================================================================


class PropertySyncManager:
    """Manages per-property sync state for a device.

    Persistent (RW_NV) properties are PENDING until echoed, SYNCED once they
    are, and OFFLINE while the device is unreachable; a settled property that
    later disagrees is re-queued. One-shots (RW) keep the fail-fast
    PENDING -> SENT -> SYNCED/ERROR lifecycle.

    Takes a plain ``device_id`` and exposes ``set_offline(bool)`` for offline
    management (unlike the mesh-layer original which reads a ConnectionStatus ref).
    """

    def __init__(
        self,
        device_id: str,
        sync_event_port: SyncEventPort | None = None,
        force_read_port: ForceReadPort | None = None,
        poll_interval_getter: Callable[[], float] | None = None,
    ) -> None:
        self._device_id = device_id
        self._property_sync: dict[str, dict[str, PropertySyncState]] = {}
        # Properties delivered this poll cycle -- skip drift detection for these,
        # since the device response may still contain pre-write values.
        self._just_delivered: set[tuple[str, str]] = set()
        self._is_offline: bool = False
        # Emission port for the unified-commands audit substrate.
        # NoopSyncEventPort by default — opt-in via composition root wiring.
        self._sync_event_port: SyncEventPort = sync_event_port or NoopSyncEventPort()
        # Force-read port (OnDemandReadQueue). Held for the composition root's
        # wiring; the write path does not enqueue reads through it.
        self._force_read_port: ForceReadPort | None = force_read_port
        # Reads the live poll cadence for the STUCK threshold, which is a
        # multiple of it rather than a number of seconds. A callable rather than
        # a value because an operator can change the interval at runtime, and a
        # value captured here would keep judging against the old rate — the
        # freshness bands read their cadence live for the same reason.
        # None leaves STUCK unjudged, which is correct for
        # every non-mesh construction site: no poll, no poll-scaled threshold.
        self._poll_interval_getter: Callable[[], float] | None = poll_interval_getter

    @property
    def device_id(self) -> str:
        return self._device_id

    def _safe_emit(self, **emit_kwargs: Any) -> None:
        """Forward to the SyncEventPort with exception isolation.

        A misbehaving port must never break the write path. Any exception
        is logged at WARNING with full traceback; the PSM state machine
        continues unaffected.
        """
        try:
            self._sync_event_port.emit(**emit_kwargs)
        except Exception:  # noqa: BLE001
            log.warning(
                "SyncEventPort.emit raised; continuing write path",
                exc_info=True,
                extra={"device_id": self._device_id, "event_kind": emit_kwargs.get("event_kind")},
            )

    # -- Node status change ---------------------------------------------------

    def handle_node_status_change(self, is_offline: bool) -> None:  # noqa: FBT001
        """Called on ONLINE<->OFFLINE transitions for this device.

        On OFFLINE: marks all PENDING/SENT properties as OFFLINE.
        On ONLINE:  re-queues all OFFLINE properties back to PENDING.

        Idempotent: no-op if the new state matches the current state.
        """
        if is_offline == self._is_offline:
            return
        self._is_offline = is_offline
        if is_offline:
            self._mark_properties_offline()
        else:
            self.kick_retries(reason="device came back online")

    def kick_retries(self, *, reason: str) -> int:
        """Make every undelivered write eligible on the very next poll.

        Called when something tells us the device is reachable again — a status
        transition, or a rejoin datagram after the device reboots. Both
        doorbells call this, and it is safe for both to fire: whichever lands
        first leaves nothing eligible, so the second is a no-op.

        Promotes OFFLINE properties back to PENDING. Since a pending value now
        rides every poll on its own, "eligible" and "pending" are the same
        thing, and this is the whole of the doorbell's job.

        ``queued_at`` is deliberately **not** reset. It is the age an operator
        reads, and the write really has been outstanding since it was accepted;
        restarting the clock on reconnect would report the outage as the write's
        age and make a long-stranded write look brand new.

        Args:
            reason: What prompted the kick; recorded in the log line.

        Returns:
            Count of properties promoted (for logging and test assertions).
        """
        count = 0
        for feature_set, props in self._property_sync.items():
            for prop_name, sync_state in props.items():
                if sync_state.sync_status != SyncStatus.OFFLINE:
                    continue
                sync_state.sync_status = SyncStatus.PENDING
                sync_state.error_message = None
                count += 1
                # Emit: OFFLINE -> PENDING (sync attribution)
                self._safe_emit(
                    device_id=self._device_id,
                    event_kind=EventKind.COMMAND_ISSUED,
                    feature_set=feature_set,
                    property_name=prop_name,
                    value=sync_state.desired,
                    previous_value=None,
                    source_kind=SourceKind.SYNC,
                    source_subsystem=SourceSubsystem.OFFLINE_REQUEUE,
                    source_actor=None,
                    request_id=None,
                    outcome=Outcome.PENDING,
                    message=f"{reason}; re-queueing undelivered writes",
                )
        if count > 0:
            log.info(
                "%s: re-queued %d properties (%s)",
                self._device_id,
                count,
                reason,
            )
        return count

    # -- Desired property API -------------------------------------------------

    def set_desired_property(
        self,
        feature_set: str,
        property_name: str,
        value: Any,
        *,
        source_kind: SourceKind | None = None,
        source_subsystem: SourceSubsystem | None = None,
        source_actor: str | None = None,
        client_ip: str | None = None,
        auth_source: str | None = None,
        request_id: str | None = None,
        undo_value: Any = None,
        access: PropAccess | None = None,
    ) -> PropertySyncState:
        """Set a desired property value with sync tracking.

        ``undo_value`` is what the device was running before this target was
        accepted. The manager cannot work it out for itself — a
        PropertySyncState holds the desired side only — so the write path,
        which can read the reported side, hands it in.

        Creates a new PENDING entry (or OFFLINE if the device is offline).
        Caches ``source_kind`` + ``source_subsystem`` on the
        PropertySyncState so later transitions (drift re-queue, resync) can
        re-emit DeviceEvents with the original attribution.

        Returns:
            The newly created PropertySyncState.
        """
        if feature_set not in self._property_sync:
            self._property_sync[feature_set] = {}

        # ``access`` comes with a set the registry does not compile (one
        # learned from the node's bundle); a compiled set's is the registry's.
        registry = get_registry()
        fs_desc = registry.features.get(feature_set)
        prop_desc = fs_desc.get_prop_by_name(property_name) if fs_desc is not None else None
        if prop_desc is not None:
            access = prop_desc.access
        elif access is None:
            access = PropAccess(0)

        # Re-accepting the target that is already outstanding is the same
        # episode continuing, not a new one, so its clock carries over. This is
        # the age an operator reads and the age STUCK is derived from: if
        # pressing Apply again restarted it, someone retrying a device that
        # never converges would keep resetting the very clock meant to expose
        # the fault, for as long as they kept trying. The rule is shared with
        # the sync table's own fold (``_entry_for_write`` in
        # desired_persistence), because the two must answer alike.
        previous = self._property_sync[feature_set].get(property_name)
        carried_queued_at = (
            previous.queued_at
            if (
                previous is not None
                and previous.queued_at is not None
                and previous.sync_status != SyncStatus.SYNCED
                and values_equal(previous.desired, value)
            )
            else None
        )

        sync_state = PropertySyncState(
            desired=value,
            sync_status=SyncStatus.PENDING,
            access=access,
            auto_captured=False,
            queued_at=carried_queued_at if carried_queued_at is not None else epoch(),
            source_kind=source_kind,
            source_subsystem=source_subsystem,
            request_id=request_id,
            undo_value=undo_value,
        )

        # Asking again for a value the node's application refused is not a new
        # question to the node: it refuses that value again without a new
        # sequence, so the gateway would never hear of it. The refusal carries
        # over, and only a different value clears it.
        if (
            previous is not None
            and previous.app_refused_code is not None
            and values_equal(previous.app_refused_value, value)
        ):
            sync_state.app_refused_code = previous.app_refused_code
            sync_state.app_refused_value = previous.app_refused_value
            sync_state.app_refusal_held = previous.app_refusal_held

        if self._is_offline:
            sync_state.sync_status = SyncStatus.OFFLINE

        self._property_sync[feature_set][property_name] = sync_state

        # Emit: PENDING (or OFFLINE) created on set_desired_property
        self._safe_emit(
            device_id=self._device_id,
            event_kind=(
                EventKind.PROPERTY_OFFLINE_QUEUED
                if sync_state.sync_status == SyncStatus.OFFLINE
                else EventKind.COMMAND_ISSUED
            ),
            feature_set=feature_set,
            property_name=property_name,
            value=value,
            previous_value=None,
            source_kind=source_kind or SourceKind.OPERATOR,
            source_subsystem=source_subsystem or SourceSubsystem.PROPERTIES_PAGE,
            source_actor=source_actor,
            client_ip=client_ip,
            auth_source=auth_source,
            request_id=request_id,
            outcome=(Outcome.OFFLINE if sync_state.sync_status == SyncStatus.OFFLINE else Outcome.PENDING),
            message=None,
        )

        log.debug(
            "Set desired %s.%s=%s for %s",
            feature_set,
            property_name,
            value,
            self._device_id,
        )
        return sync_state

    def get_pending_desired_data(self) -> dict[str, dict[str, Any]]:
        """Return every unconverged property, for transmission on this poll.

        The whole delivery rule: if the device has not echoed it back, send it
        again. No backoff to expire, no attempt to count, no eligibility window
        to be outside of — a value that has not landed rides *every* poll for as
        long as the operator's target stands.

        This is cheaper than the ladder it replaces, not more expensive. Poll
        payloads are already being built and sent on a fixed interval; the
        pending set only holds properties that have genuinely not converged, and
        one that has converged leaves the set entirely.

        The one exception is a value a node's application has refused and
        remembers refusing (``holds_app_refusal``): the node would refuse it
        again unasked, so it stays pending, shown as refused, and is not sent
        until the operator asks for something else. The hold is per set,
        because the application judges a set's group as a whole: once any other
        write of the set is on its way, the held ones go with it, so the node
        judges the group the operator now means, not that write beside the
        values it already holds.
        """
        result: dict[str, dict[str, Any]] = {}
        for feature_set, props in self._property_sync.items():
            pending = {
                prop_name: sync_state
                for prop_name, sync_state in props.items()
                if sync_state.sync_status in (SyncStatus.PENDING, SyncStatus.SENT)
            }
            if all(sync_state.holds_app_refusal() for sync_state in pending.values()):
                continue
            result[feature_set] = {prop_name: sync_state.desired for prop_name, sync_state in pending.items()}
        return result

    def get_earliest_queue_time(self) -> float | None:
        """Get earliest queued_at from pending properties.

        Used by observability/performance tracking to calculate
        command latency (queue-to-ack time).

        Returns:
            Unix timestamp of earliest pending property, or None if no pending.
        """
        pending_times = [
            state.queued_at
            for props in self._property_sync.values()
            for state in props.values()
            if state.sync_status in (SyncStatus.PENDING, SyncStatus.SENT) and state.queued_at
        ]
        return min(pending_times) if pending_times else None

    def mark_properties_refused(self, sent_data: dict[str, dict[str, Any]], code: int, code_name: str) -> None:
        """Record that the device answered a poll carrying these properties with a non-success code.

        A 4.xx is the device *responding* — it heard the write and declined it.
        That is a different fact from silence, and the difference is invisible
        in every other signal: under ride-every-poll a refused write and an
        unreachable device both sit pending and both get re-sent on the next
        poll, indefinitely.

        Deliberately no status change. The property keeps riding the poll,
        because a refusal is not proof the target will never be accepted —
        firmware can decline a write it is momentarily not ready for. This
        method records evidence; turning it into an operator-facing reason is
        the read surface's job.

        Recorded even where the desired value has moved on since the send. The
        code describes what the device said about *that* poll, and the next
        successful poll clears it either way.
        """
        for feature_set, sent_props in sent_data.items():
            fs_sync = self._property_sync.get(feature_set)
            if not fs_sync:
                continue
            for prop_name in sent_props:
                sync_state = fs_sync.get(prop_name)
                if sync_state is None:
                    continue
                sync_state.refused_code = code
                sync_state.refused_code_name = code_name
                # A 4.xx is an answer, so the device is demonstrably reachable —
                # the same evidence the success path relies on. Without this
                # call the refused reason would be unreachable in the event
                # stream: the success path clears refused_code before it judges,
                # so a write that is only ever declined would emit "timeout" or,
                # if it is declined every time, nothing at all.
                self._maybe_emit_stuck(feature_set, prop_name, sync_state)

    def mark_app_refused(self, feature_set: str, code: int, *, held: bool) -> list[str]:
        """Record that a node's application refused a write to ``feature_set``.

        ``app.wrRefused`` names the set and the code, never the properties, so
        every write of that set the node has been sent and has not taken is
        the refused one: pending, and sent at least once. A write the operator
        made after the last send is not tagged; the node has not judged it.

        ``held`` is whether the node remembers the refusal (codes 1 to 253):
        then the value is not sent again until the operator changes it
        (``get_pending_desired_data``). Either way the property stays PENDING
        and reads as stuck, ``refused: code N``.

        Returns the properties tagged.
        """
        tagged: list[str] = []
        for prop_name, sync_state in self._property_sync.get(feature_set, {}).items():
            if sync_state.sync_status != SyncStatus.PENDING or sync_state.sent_at is None:
                continue
            if sync_state.app_refused_code != code:
                # A new verdict is a new reason: let the stuck event say it,
                # even where a timeout already latched one for this episode.
                sync_state.stuck_since = None
            sync_state.app_refused_code = code
            sync_state.app_refused_value = sync_state.desired
            sync_state.app_refusal_held = held
            tagged.append(prop_name)
            self._maybe_emit_stuck(feature_set, prop_name, sync_state)
        return tagged

    def forget_app_refusals(self) -> int:
        """Forget every application refusal, held or not, so the values are sent again.

        For a node that has forgotten them itself: it restarted (its sequence
        went back), so it judges each value afresh. Returns how many were
        forgotten.
        """
        forgotten = 0
        for props in self._property_sync.values():
            for sync_state in props.values():
                if sync_state.app_refused_code is not None:
                    sync_state.clear_app_refusal()
                    sync_state.stuck_since = None
                    forgotten += 1
        return forgotten

    def mark_properties_delivered(self, sent_data: dict[str, dict[str, Any]]) -> None:
        """Settle delivered properties according to their drift policy.

        Only acts on a property if its desired value still matches what was
        actually sent.  This prevents a race where a new write arrives during
        the RPC and gets incorrectly marked as delivered.

        Populates ``_just_delivered`` so ``process_reported_values()`` skips
        drift detection for these properties this cycle.

        An NV write stays pending until its echo: the node reports a sequence
        and re-sends what was lost, so the echo arrives in its ordinary report.
        """
        self._just_delivered.clear()
        for feature_set, sent_props in sent_data.items():
            fs_sync = self._property_sync.get(feature_set)
            if not fs_sync:
                continue
            for prop_name, sent_value in sent_props.items():
                sync_state = fs_sync.get(prop_name)
                if sync_state is None:
                    continue
                # This poll carried the property and the device answered
                # successfully, so any refusal from an earlier send is spent.
                # Cleared ahead of the filters below rather than inside them:
                # both of them walk *past* a property without settling it, so a
                # clear placed after them would survive on exactly the states
                # that never reach it — an ERROR entry would keep advertising a
                # refusal the device has since stopped making.
                sync_state.refused_code = None
                sync_state.refused_code_name = None
                if sync_state.sync_status != SyncStatus.PENDING:
                    continue
                # Only mark delivered if the value wasn't overwritten during RPC
                if not values_equal(sync_state.desired, sent_value):
                    continue
                # Emit before mark_synced so the event reflects
                # the actual mid-transition state (CoAP ACK received, still PENDING).
                self._safe_emit(
                    device_id=self._device_id,
                    event_kind=EventKind.PROPERTY_SENT,
                    feature_set=feature_set,
                    property_name=prop_name,
                    value=sent_value,
                    previous_value=None,
                    source_kind=sync_state.source_kind or SourceKind.OPERATOR,
                    source_subsystem=(sync_state.source_subsystem or SourceSubsystem.PROPERTIES_PAGE),
                    source_actor=None,
                    request_id=sync_state.request_id,
                    outcome=Outcome.SENT,
                    message=None,
                )
                sync_state.sent_at = epoch()
                self._just_delivered.add((feature_set, prop_name))

                policy = drift_policy_for(feature_set, prop_name, sync_state.access)

                if policy in (DriftPolicy.SETTLE_ON_ACK, DriftPolicy.BYPASS):
                    # RW fire-and-forget or ORCHESTRATION_OWNED: mark synced immediately.
                    sync_state.mark_synced()
                    # Plain fire-and-forget (RW, not orchestration-owned): drop the
                    # desired entry so the API stops reporting a stale value.
                    if is_fire_and_forget(sync_state.access) and not is_orchestration_owned(feature_set, prop_name):
                        del fs_sync[prop_name]
                        if not fs_sync:
                            del self._property_sync[feature_set]
                elif policy == DriftPolicy.AWAIT_ECHO:
                    # RW_NV: stay PENDING. A transport ACK says the request was
                    # received, not that the setting was stored — and storing it
                    # is the thing an operator asked for. Only the device saying
                    # the value back clears this, in process_reported_values.
                    #
                    # Nothing to assign: the state is already PENDING (that is
                    # the precondition for reaching this loop body at all). The
                    # branch exists to say so out loud, because "the ACK does not
                    # settle an NV write" is the whole of the change here and an
                    # empty else would read as an oversight.
                    #
                    # The check lives on the poll answer rather than on a timer
                    # because "online" is the half of the STUCK predicate a
                    # sweep cannot establish: it would have to ask the registry
                    # whether the device was reachable, and would be judging a
                    # device that had not just demonstrated it. Here, the device
                    # answered — that is the evidence, and it is fresh.
                    self._maybe_emit_stuck(feature_set, prop_name, sync_state)
                    log.debug(
                        "%s: %s.%s acked, still pending its echo",
                        self._device_id,
                        feature_set,
                        prop_name,
                    )

    def _maybe_emit_stuck(
        self,
        feature_set: str,
        prop_name: str,
        sync_state: PropertySyncState,
    ) -> bool:
        """Emit one PROPERTY_STUCK event if this episode has run too long.

        Call this from anywhere the device has just answered a poll carrying the
        property — successfully or with a refusal. Online-ness is the one half of
        the predicate the caller establishes and this method cannot; everything
        else is computed here, so the two call sites cannot drift into disagreeing
        about what counts as stuck.

        Returns True when it emitted, so callers and tests can tell a fired
        event from a latched one.
        """
        if sync_state.stuck_since is not None:
            return False
        if self._poll_interval_getter is None:
            return False
        queued_at = sync_state.queued_at
        if queued_at is None:
            return False

        elapsed = epoch() - queued_at
        stuck, reason = compute_stuck(
            is_pending=sync_state.sync_status == SyncStatus.PENDING,
            is_online=True,
            is_persistent=drift_policy_for(feature_set, prop_name, sync_state.access) == DriftPolicy.AWAIT_ECHO,
            seconds_pending=elapsed,
            poll_interval_sec=self._poll_interval_getter(),
            was_refused=sync_state.refused_code is not None,
            app_refused_code=sync_state.app_refused_code,
        )
        if not stuck:
            return False

        sync_state.stuck_since = epoch()
        log.warning(
            "Property stuck: %s %s.%s unechoed for %.0fs while the device is answering (%s)",
            self._device_id,
            feature_set,
            prop_name,
            elapsed,
            reason,
        )
        self._safe_emit(
            device_id=self._device_id,
            event_kind=EventKind.PROPERTY_STUCK,
            feature_set=feature_set,
            property_name=prop_name,
            value=sync_state.desired,
            previous_value=None,
            source_kind=SourceKind.SYNC,
            source_subsystem=SourceSubsystem.POLL_OBSERVED,
            source_actor=None,
            request_id=sync_state.request_id,
            # Not ERROR: nothing failed and nothing stopped. The write is still
            # riding every poll; it has simply been doing so for a while.
            outcome=Outcome.PENDING,
            message=f"unechoed for {elapsed / 60:.0f} min while the device is answering ({reason})",
        )
        return True

    def process_reported_values(self, reported_data: dict[str, Any]) -> None:  # noqa: C901
        """Fold a poll response into the sync states. The only place they settle.

        Two things happen here, and nothing else does:

        - **A pending write converges** when the device reports the value back.
          The echo is the *only* evidence that clears a persistent write — the
          transport ACK never does, because it says the request arrived, not
          that the setting was stored.
        - **A settled property drifts** when the device reports something other
          than the standing target, and is re-queued to be sent again.

        A poll that does neither costs nothing: the value simply rides the next
        one. There is no counter to advance and no window to run out of, so
        this never needs to distinguish "not yet" from "too late".
        """
        # Wrap outer iteration so the fire-and-forget deletion below can prune
        # an empty feature_set dict without mutating during iteration.
        for feature_set, props in list(self._property_sync.items()):
            reported_feature = reported_data.get(feature_set, {})

            for prop_name, sync_state in list(props.items()):
                reported_value = reported_feature.get(prop_name)

                if sync_state.sync_status in (
                    SyncStatus.PENDING,
                    SyncStatus.SENT,
                    SyncStatus.OFFLINE,
                ):
                    # Fire-and-forget (RW non-NV): mark SYNCED on first successful send;
                    # firmware self-clears so reported value need not match desired.
                    #
                    # Gated on SENT specifically. "Delivered" is a claim about
                    # something that went on the wire, and an OFFLINE entry by
                    # definition did not — reporting success for it would tell
                    # an operator their identify fired when no packet ever left.
                    # Since one-shots are failed rather than parked, an
                    # OFFLINE fire-and-forget entry should not exist at all;
                    # this keeps the claim honest if one ever does.
                    if is_fire_and_forget(sync_state.access) and sync_state.sync_status == SyncStatus.SENT:
                        sync_state.mark_synced()
                        log.info(
                            "%s: %s.%s fire-and-forget delivered (value=%s)",
                            self._device_id,
                            feature_set,
                            prop_name,
                            sync_state.desired,
                        )
                        # Emit: fire-and-forget -> SYNCED
                        self._safe_emit(
                            device_id=self._device_id,
                            event_kind=EventKind.PROPERTY_SYNCED,
                            feature_set=feature_set,
                            property_name=prop_name,
                            value=sync_state.desired,
                            previous_value=None,
                            source_kind=sync_state.source_kind or SourceKind.OPERATOR,
                            source_subsystem=(sync_state.source_subsystem or SourceSubsystem.PROPERTIES_PAGE),
                            source_actor=None,
                            request_id=sync_state.request_id,
                            outcome=Outcome.SYNCED,
                            message=None,
                        )
                        # Plain fire-and-forget (RW, not orchestration-owned): drop
                        # the desired entry so the API stops reporting a stale value.
                        if not is_orchestration_owned(feature_set, prop_name):
                            del props[prop_name]
                            if not props:
                                del self._property_sync[feature_set]
                    elif values_equal(sync_state.desired, reported_value):
                        sync_state.mark_synced()
                        log.info(
                            "%s: %s.%s synced (desired=%s, reported=%s)",
                            self._device_id,
                            feature_set,
                            prop_name,
                            sync_state.desired,
                            reported_value,
                        )
                        # Emit: value-match -> SYNCED
                        self._safe_emit(
                            device_id=self._device_id,
                            event_kind=EventKind.PROPERTY_SYNCED,
                            feature_set=feature_set,
                            property_name=prop_name,
                            value=sync_state.desired,
                            previous_value=reported_value,
                            source_kind=sync_state.source_kind or SourceKind.OPERATOR,
                            source_subsystem=(sync_state.source_subsystem or SourceSubsystem.PROPERTIES_PAGE),
                            source_actor=None,
                            request_id=sync_state.request_id,
                            outcome=Outcome.SYNCED,
                            message=None,
                        )
                    else:
                        # Not converged. Nothing to record and nothing to
                        # escalate: the value goes out again on the next poll,
                        # exactly as it did on this one. How long that has been
                        # true is already answerable from ``queued_at``, which
                        # is what the operator-facing age and the STUCK verdict
                        # are derived from — a counter here would be a second,
                        # divergent answer to the same question.
                        log.debug(
                            "%s: %s.%s not yet echoed (desired=%s, reported=%s)",
                            self._device_id,
                            feature_set,
                            prop_name,
                            sync_state.desired,
                            reported_value,
                        )

                elif sync_state.sync_status == SyncStatus.SYNCED:
                    # Settled, but the device now disagrees: re-queue it.
                    if is_orchestration_owned(feature_set, prop_name) or is_fire_and_forget(sync_state.access):
                        continue
                    # Skip drift detection for properties delivered this cycle
                    if (feature_set, prop_name) in self._just_delivered:
                        continue
                    # `reported_value is None` means the device did not include this
                    # property in its current poll response — treat as "not observed
                    # this cycle", not "drifted". Without this guard, properties whose
                    # feature set is reported intermittently thrash SYNCED -> PENDING
                    # every cycle.
                    if reported_value is None:
                        continue
                    if not values_equal(sync_state.desired, reported_value):
                        log.info(
                            "%s: %s.%s drifted (desired=%s, reported=%s), re-queuing",
                            self._device_id,
                            feature_set,
                            prop_name,
                            sync_state.desired,
                            reported_value,
                        )
                        sync_state.sync_status = SyncStatus.PENDING
                        sync_state.queued_at = epoch()
                        # A new episode, not yet sent: the last send was of an
                        # episode the node accepted, so a refusal arriving now
                        # is not about this one (mark_app_refused).
                        sync_state.sent_at = None

                        # Emit: drift detected -> REPORTED_DRIFT
                        self._safe_emit(
                            device_id=self._device_id,
                            event_kind=EventKind.REPORTED_DRIFT,
                            feature_set=feature_set,
                            property_name=prop_name,
                            value=sync_state.desired,
                            previous_value=reported_value,
                            source_kind=SourceKind.SYNC,
                            source_subsystem=SourceSubsystem.TWIN_WINS,
                            source_actor=None,
                            request_id=None,
                            outcome=Outcome.PENDING,
                            message=(
                                f"device reported {reported_value!r}, "
                                f"gateway desires {sync_state.desired!r}, re-enforcing"
                            ),
                        )

        # Clear just-delivered set -- grace period is exactly one cycle
        self._just_delivered.clear()

    def capture_nv_defaults(
        self,
        reported_data: dict[str, Any],
        nv_properties: dict[str, set[Any]],
    ) -> int:
        """Auto-capture NV property values from device report.

        For each reported NV property not already tracked, creates a
        SYNCED entry with ``auto_captured=True``.  This enables drift
        protection for properties the user never explicitly set.

        Returns:
            Count of newly captured properties.
        """
        captured = 0
        for feature_set, nv_props in nv_properties.items():
            reported_feature = reported_data.get(feature_set, {})
            if not reported_feature:
                continue

            # sorted() because nv_props is a set, and this loop emits one
            # operator-visible event per property it captures. Iterating the
            # set directly orders those events by string hash, which Python
            # randomizes per process -- so the same first poll over the same
            # fleet writes the event log in a different order on every boot.
            for prop_name in sorted(nv_props):
                if is_orchestration_owned(feature_set, prop_name):
                    continue
                # Skip if already tracked
                existing = self._property_sync.get(feature_set, {}).get(prop_name)
                if existing is not None:
                    continue

                reported_value = reported_feature.get(prop_name)
                if reported_value is None:
                    continue

                if feature_set not in self._property_sync:
                    self._property_sync[feature_set] = {}

                self._property_sync[feature_set][prop_name] = PropertySyncState(
                    desired=reported_value,
                    sync_status=SyncStatus.SYNCED,
                    access=PropAccess.RW_NV,
                    auto_captured=True,
                    source_kind=SourceKind.SYNC,
                    source_subsystem=SourceSubsystem.NV_AUTO_CAPTURE,
                )
                captured += 1

                # Emit: NV auto-capture
                self._safe_emit(
                    device_id=self._device_id,
                    event_kind=EventKind.COMMAND_ISSUED,
                    feature_set=feature_set,
                    property_name=prop_name,
                    value=reported_value,
                    previous_value=None,
                    source_kind=SourceKind.SYNC,
                    source_subsystem=SourceSubsystem.NV_AUTO_CAPTURE,
                    source_actor=None,
                    request_id=None,
                    outcome=Outcome.SYNCED,
                    message="captured device-reported RW_NV value as gateway desired",
                )

        if captured > 0:
            log.info("Auto-captured %d NV defaults for %s", captured, self._device_id)
        return captured

    def _mark_properties_offline(self) -> None:
        """Settle every still-being-driven property now that the device is gone.

        A standing setting waits: it is parked OFFLINE and re-queued when the
        device comes back, because "hold the setpoint at 30" is still true an
        hour from now.

        A one-shot does not wait. "Identify yourself" means now, and an
        identify that fires whenever the device next happens to reappear is
        worse than one that never fires: the operator has long since walked to
        another row, and a light comes on next to someone who did not ask for
        it. The write is failed here instead, so the operator learns inside the
        poll window and can decide for themselves whether to press it again.
        """
        for feature_set, props in self._property_sync.items():
            for prop_name, sync_state in props.items():
                was_active = sync_state.sync_status in (SyncStatus.PENDING, SyncStatus.SENT)
                if not was_active:
                    continue

                if is_fire_and_forget(sync_state.access):
                    self._fail_undelivered_one_shot(feature_set, prop_name, sync_state)
                    continue

                sync_state.mark_offline()
                if sync_state.sync_status == SyncStatus.OFFLINE:
                    # Emit: -> OFFLINE (preserve source attribution)
                    self._safe_emit(
                        device_id=self._device_id,
                        event_kind=EventKind.PROPERTY_OFFLINE_QUEUED,
                        feature_set=feature_set,
                        property_name=prop_name,
                        value=sync_state.desired,
                        previous_value=None,
                        source_kind=sync_state.source_kind or SourceKind.OPERATOR,
                        source_subsystem=(sync_state.source_subsystem or SourceSubsystem.PROPERTIES_PAGE),
                        source_actor=None,
                        request_id=None,
                        outcome=Outcome.OFFLINE,
                        message=None,
                    )

    def fail_one_shots_after_missed_poll(self) -> int:
        """A poll went unanswered — every one-shot in flight has missed its window.

        Returns the number failed, for logging and test assertions.

        This is the "one poll, thumbs up or thumbs down" half of the rule that a
        one-shot does not wait. Without it a one-shot sits in SENT while the device
        misses poll after poll, and only gets a verdict once the node has missed
        enough of them to be declared OFFLINE — three polls of an operator
        watching a control that says nothing, for a command whose entire meaning
        was "now".

        Both PENDING and SENT count as in flight. SENT was put on the wire and
        nothing came back. PENDING was not sent at all, which is not better: the
        device it was about to be sent to is the one that just failed to answer,
        and the alternative to failing it is carrying it forward to some later
        poll, which is exactly the parked one-shot that rule forbids.
        """
        failed = 0
        for feature_set, props in self._property_sync.items():
            for prop_name, sync_state in props.items():
                if not is_fire_and_forget(sync_state.access):
                    continue
                if sync_state.sync_status not in (SyncStatus.PENDING, SyncStatus.SENT):
                    continue
                self._fail_undelivered_one_shot(feature_set, prop_name, sync_state)
                failed += 1
        return failed

    def _fail_undelivered_one_shot(
        self,
        feature_set: str,
        prop_name: str,
        sync_state: PropertySyncState,
    ) -> None:
        """Give a one-shot a thumbs-down and stop driving it.

        The state is left in ERROR rather than deleted. Deleting it is what the
        success path does, because a delivered one-shot has nothing left to say;
        a failed one does, and an operator who pressed a button is owed the
        answer. The next write to the same property replaces this state, so it
        cannot accumulate.

        The message says what to do rather than what went wrong internally: the
        recovery for a one-shot is pressing the control again, and there is no
        queued intent for anything to resume on the operator's behalf.
        """
        sync_state.mark_error(ONE_SHOT_UNDELIVERED_MESSAGE)
        log.info(
            "%s: %s.%s not delivered — one-shot failed rather than queued",
            self._device_id,
            feature_set,
            prop_name,
        )
        self._safe_emit(
            device_id=self._device_id,
            event_kind=EventKind.PROPERTY_ERROR,
            feature_set=feature_set,
            property_name=prop_name,
            value=sync_state.desired,
            previous_value=None,
            source_kind=sync_state.source_kind or SourceKind.OPERATOR,
            source_subsystem=(sync_state.source_subsystem or SourceSubsystem.PROPERTIES_PAGE),
            source_actor=None,
            request_id=sync_state.request_id,
            outcome=Outcome.ERROR,
            message=sync_state.error_message,
        )

    # -- Query API ------------------------------------------------------------

    def get_property_sync_state(
        self,
        feature_set: str,
        property_name: str,
    ) -> PropertySyncState | None:
        """Get sync state for a specific property, or None if not tracked."""
        return self._property_sync.get(feature_set, {}).get(property_name)

    def get_all_property_sync_states(self) -> dict[str, dict[str, PropertySyncState]]:
        """Get all property sync states (shallow copy per feature set)."""
        return {fs: props.copy() for fs, props in self._property_sync.items()}

    def seed_states(self, states: dict[str, dict[str, PropertySyncState]]) -> None:
        """Install state restored from the durable table on a fresh manager.

        Only ever called on a manager that has just been constructed, so an
        existing entry means something raced ahead of the seed; the live entry
        wins, because it reflects an operator action taken since boot and the
        seed reflects one taken before it.
        """
        for feature_set, props in states.items():
            existing = self._property_sync.setdefault(feature_set, {})
            for prop, state in props.items():
                existing.setdefault(prop, state)

    def clear_all_sync_states(self) -> None:
        """Clear all property sync states (used when entering detached mode)."""
        self._property_sync.clear()

    def clear_auto_captured(self) -> int:
        """Remove all auto-captured properties, leaving user-set values intact.

        Useful after firmware updates when NV defaults may change.

        Returns:
            Count of removed properties.
        """
        removed = 0
        for feature_set in list(self._property_sync.keys()):
            props = self._property_sync[feature_set]
            auto_props = [name for name, state in props.items() if state.auto_captured]
            for prop_name in auto_props:
                del props[prop_name]
                removed += 1
            if not props:
                del self._property_sync[feature_set]

        if removed > 0:
            log.info("Cleared %d auto-captured properties for %s", removed, self._device_id)
        return removed


# =============================================================================
#                     MESH COMPATIBILITY ADAPTER
# =============================================================================


class MeshCompatSyncManager:
    """Adapter bridging PropertySyncManager with mesh layer's NodeStatusProvider.

    The mesh layer's ``poll_node()`` calls methods on ``node_twin._sync_manager``
    directly.  This adapter wraps a ``PropertySyncManager`` and keeps the PSM's
    offline flag coherent on the mesh-driven offline path (see
    ``mark_properties_offline``).

    Every method called on ``_sync_manager`` across the codebase is implemented
    here; adding a mesh-layer call site means adding a delegate.
    """

    def __init__(self, sync_manager: PropertySyncManager, node_status_ref: Any) -> None:
        self._psm = sync_manager
        self._node_status_ref = node_status_ref

    # -- Delegated methods (all 11 called by production code) ------------------

    def set_desired_property(
        self,
        feature_set: str,
        property_name: str,
        value: Any,
        *,
        source_kind: SourceKind | None = None,
        source_subsystem: SourceSubsystem | None = None,
        source_actor: str | None = None,
        client_ip: str | None = None,
        auth_source: str | None = None,
        request_id: str | None = None,
        undo_value: Any = None,
        access: PropAccess | None = None,
    ) -> PropertySyncState:
        return self._psm.set_desired_property(
            feature_set,
            property_name,
            value,
            source_kind=source_kind,
            source_subsystem=source_subsystem,
            source_actor=source_actor,
            client_ip=client_ip,
            auth_source=auth_source,
            request_id=request_id,
            undo_value=undo_value,
            access=access,
        )

    def get_pending_desired_data(self) -> dict[str, dict[str, Any]]:
        return self._psm.get_pending_desired_data()

    def mark_properties_delivered(self, sent_data: dict[str, dict[str, Any]]) -> None:
        self._psm.mark_properties_delivered(sent_data)

    def mark_properties_refused(self, sent_data: dict[str, dict[str, Any]], code: int, code_name: str) -> None:
        self._psm.mark_properties_refused(sent_data, code, code_name)

    def process_reported_values(self, reported_data: dict[str, Any]) -> None:
        self._psm.process_reported_values(reported_data)

    def capture_nv_defaults(
        self,
        reported_data: dict[str, Any],
        nv_properties: dict[str, set[Any]],
    ) -> int:
        return self._psm.capture_nv_defaults(reported_data, nv_properties)

    def mark_properties_offline(self) -> None:
        # Route through handle_node_status_change so _is_offline flips with
        # the property states. Bypassing the flag with
        # _mark_properties_offline() would leave the PSM believing the device
        # is online on the UNKNOWN→OFFLINE path (record_failed_poll reports no
        # transition there, so the status observer never fires): on rejoin,
        # handle_node_status_change(is_offline=False) would return early,
        # nothing would be requeued, and process_reported_values' SENT/OFFLINE
        # branch would mark never-sent fire-and-forget writes (e.g. identify's
        # do_id) SYNCED with no CoAP write ever having happened. Idempotent, so the
        # gateway's per-failed-poll invocation is safe.
        self._psm.handle_node_status_change(is_offline=True)

    def fail_one_shots_after_missed_poll(self) -> int:
        return self._psm.fail_one_shots_after_missed_poll()

    def get_property_sync_state(
        self,
        feature_set: str,
        property_name: str,
    ) -> PropertySyncState | None:
        return self._psm.get_property_sync_state(feature_set, property_name)

    def get_all_property_sync_states(self) -> dict[str, dict[str, PropertySyncState]]:
        return self._psm.get_all_property_sync_states()

    def get_earliest_queue_time(self) -> float | None:
        return self._psm.get_earliest_queue_time()

    def clear_all_sync_states(self) -> None:
        self._psm.clear_all_sync_states()

    def seed_states(self, states: dict[str, dict[str, PropertySyncState]]) -> None:
        self._psm.seed_states(states)


# =============================================================================
#                         COMMANDS MANAGER
# =============================================================================


class CommandsManager:
    """Global singleton managing the command lifecycle for all devices.

    Owns:
    - Registry of per-device PropertySyncManager instances
    - NV property registry cache (which properties are RW_NV)
    - Factory method for creating mesh-compatible sync managers

    Wired at startup via ``wire()`` with deferred function references
    to avoid circular imports with MeshServicePort.
    """

    def __init__(
        self,
        sync_event_port: SyncEventPort | None = None,
        force_read_port: ForceReadPort | None = None,
    ) -> None:
        self._sync_managers: dict[str, PropertySyncManager] = {}
        self._nv_property_registry: dict[str, set[Any]] | None = None

        # Deferred injection — set by wire() after MeshServicePort is available
        self._set_desired_fn: Callable[..., dict[str, Any]] | None = None
        self._request_expedited_poll_fn: Callable[[str], None] | None = None

        # Audit substrate emission port shared with every PropertySyncManager
        # created via ``get_or_create``. NoopSyncEventPort by default so existing
        # zero-arg construction sites keep working.
        self._sync_event_port: SyncEventPort = sync_event_port or NoopSyncEventPort()

        # ForceReadPort (OnDemandReadQueue) forwarded to each PropertySyncManager
        # so an acked NV write can request fresh evidence on the next poll.
        self._force_read_port: ForceReadPort | None = force_read_port

        # Restores a device's sync state from the durable table the first time
        # its manager is built. Set after startup rather than injected here:
        # the mesh is initialized before the Store exists, so there is nothing
        # to read from at construction time.
        self._seed_fn: Callable[[str], dict[str, dict[str, PropertySyncState]]] | None = None

        # Reads the live mesh poll cadence for the STUCK threshold. Set after
        # startup rather than injected here: the MeshService is constructed
        # after this manager, so there is nothing to read from yet. Every
        # PropertySyncManager is handed ``self._read_poll_interval`` instead of
        # the getter itself, so managers built before the source is wired pick
        # it up as soon as it exists.
        self._poll_interval_getter: Callable[[], float] | None = None

    def set_poll_interval_source(self, getter: Callable[[], float]) -> None:
        """Wire the live poll-cadence reader the STUCK threshold scales to."""
        self._poll_interval_getter = getter

    def _read_poll_interval(self) -> float:
        """Current poll cadence, or 0 when no source is wired.

        Zero is the refusal value: ``compute_stuck`` declines to judge against a
        non-positive interval rather than declaring everything stuck, so an
        unwired manager simply never emits the event.
        """
        if self._poll_interval_getter is None:
            return 0.0
        try:
            return float(self._poll_interval_getter())
        except (TypeError, ValueError):
            return 0.0

    def set_seed_source(
        self,
        seed_fn: Callable[[str], dict[str, dict[str, PropertySyncState]]],
    ) -> None:
        """Install the callable that rebuilds a device's state after a restart."""
        self._seed_fn = seed_fn

    def wire(
        self,
        *,
        set_desired_fn: Callable[..., dict[str, Any]],
        request_expedited_poll_fn: Callable[[str], None],
    ) -> None:
        """Inject MeshServicePort function references after startup.

        This deferred wiring avoids the circular dependency:
        commands → MeshServicePort → MeshGateway → commands
        """
        self._set_desired_fn = set_desired_fn
        self._request_expedited_poll_fn = request_expedited_poll_fn

    @property
    def nv_property_registry(self) -> dict[str, set[Any]]:
        """Lazy-initialized NV property registry."""
        if self._nv_property_registry is None:
            self._nv_property_registry = get_nv_property_names()
        return self._nv_property_registry

    def get_or_create(self, device_id: str) -> PropertySyncManager:
        """Get or create a PropertySyncManager for a device.

        On first creation the manager is seeded from the durable sync table, so
        a gateway restart resumes each property's episode where it left off
        instead of starting every one of them over at attempt zero.
        """
        if device_id not in self._sync_managers:
            manager = PropertySyncManager(
                device_id,
                self._sync_event_port,
                self._force_read_port,
                poll_interval_getter=self._read_poll_interval,
            )
            if self._seed_fn is not None:
                try:
                    manager.seed_states(self._seed_fn(device_id))
                except Exception:
                    # A device whose stored state cannot be read must still get
                    # a working manager; it just starts empty, which is exactly
                    # the pre-table behaviour.
                    log.exception("Failed to seed sync state for %s; starting empty", device_id)
            self._sync_managers[device_id] = manager
        return self._sync_managers[device_id]

    def get_existing_sync_manager(self, device_id: str) -> PropertySyncManager | None:
        """Return the existing sync manager for a device, or None if none exists.

        Unlike get_or_create, this does NOT allocate a new PropertySyncManager
        for unknown devices. Callers that only need to act on devices with
        queued writes (e.g. status-change observers) should use this accessor
        to avoid unbounded memory growth from empty managers.
        """
        return self._sync_managers.get(device_id)

    def remove(self, device_id: str) -> None:
        """Drop the PropertySyncManager for *device_id* on delete."""
        self._sync_managers.pop(device_id, None)

    def create_mesh_sync_manager(self, node_mac: str, node_status_ref: Any) -> MeshCompatSyncManager:
        """Factory for mesh layer injection.

        Creates a PropertySyncManager owned by this CommandsManager,
        wraps it in a MeshCompatSyncManager for the mesh layer.

        Args:
            node_mac: Device MAC / ID.
            node_status_ref: The TransportNodeProxy (implements .status property).

        Returns:
            A MeshCompatSyncManager suitable for TransportNodeProxy._sync_manager.
        """
        psm = self.get_or_create(node_mac)
        return MeshCompatSyncManager(psm, node_status_ref)
