# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Enums for the unified commands audit substrate.

EventKind — what kind of event is being recorded.
Outcome — the result of an action at the moment of recording.
CancellationContract — what cancel means per command kind.
CommandStatus — lifecycle status of a Command.
CommandKind — the type of a Command.

EventKind and CommandKind are open vocabularies (``src.core.shared.vocabularies``):
their members are the core's values, and a pack registers its own kinds by name
in ``PackRegistration.vocabularies``.
"""

from __future__ import annotations

from enum import Enum

from src.core.shared.vocabularies import OpenVocabulary


class EventKind(OpenVocabulary):
    """The flavor of a DeviceEvent."""

    COMMAND_ISSUED = "command_issued"
    """A Command was accepted by CommandService and dispatched to its handler.
    Emitted by ``CommandService._emit_command_event`` — one per target device,
    or a single ``fleet`` event for fleet-scoped kinds. Subsequent per-device
    write activity surfaces as PROPERTY_SENT / PROPERTY_SYNCED."""

    PROPERTY_SENT = "property_sent"
    """CoAP ACK received (PSM transitioned to SYNCED via ACK path)."""

    PROPERTY_SYNCED = "property_synced"
    """Reported value matches desired."""

    PROPERTY_ERROR = "property_error"
    """Sync threshold exceeded; property gave up."""

    PROPERTY_OFFLINE_QUEUED = "property_offline_queued"
    """RW_NV property stored for replay on reconnect."""

    PROPERTY_STUCK = "property_stuck"
    """A persistent write has been riding the poll, unechoed, on a device that is
    answering, for longer than about two poll intervals.

    Emitted once per episode, not once per poll: under ride-every-poll the
    condition is true on every subsequent cycle, and an event per cycle would
    bury the log it is meant to draw attention to. The latch clears when the
    write converges, so a device that gets stuck, recovers, and gets stuck again
    produces two events rather than one.

    Outcome is PENDING, not ERROR. Nothing has failed and nothing has stopped —
    the write is still being delivered on every poll. The event says it is taking
    unusually long, which is a fact about elapsed time, not a verdict about the
    device."""

    REPORTED_DRIFT = "reported_drift"
    """Twin Wins re-queue fired — desired and reported diverged."""

    REPORTED_CHANGE = "reported_change"
    """Device-initiated state change observed via poll (no gateway intent)."""

    FORCE_READ_RETURNED = "force_read_returned"
    """A deadband-bypassing on-demand read was drained on a poll and
    the targeted properties' values returned — recorded even when a value is
    unchanged (which a plain REPORTED_CHANGE can never show). ``value`` holds
    {prop: value} for the targeted props present in the response; ``message``
    carries ``latency_ms=<enqueue→response>``. Emitted by
    ``force_read_event_handler``."""

    COMMAND_CANCELLED = "command_cancelled"
    """A Command was cancelled (operator DELETE, system condition cleared)."""

    COMMAND_FAILED = "command_failed"
    """A Command's handler raised during execute. Distinguishes a true failure
    from an intentional cancellation in the audit trail."""

    RING3_ESCALATION_REQUESTED = "ring3_escalation_requested"
    """Retired: nothing emits it. It was the request for an automatic
    border-router restart, which the gateway does not make. It stays because
    it is a value of the ``kinds`` filter on
    ``GET /api/v1/devices/{device_id}/events``, so a client may still send it."""


class Outcome(str, Enum):
    """Result tag on each DeviceEvent."""

    PENDING = "pending"
    SENT = "sent"
    SYNCED = "synced"
    ERROR = "error"
    OFFLINE = "offline"
    CANCELLED = "cancelled"
    OBSERVED = "observed"
    """Passive — device reported a change without our intent."""


class CancellationContract(str, Enum):
    """What a Command's cancel button guarantees."""

    IMMEDIATE = "immediate"
    """Cancel stops further wire activity right now."""

    SOFT_TICK = "soft_tick"
    """Cancel applies at next orchestrator tick; in-flight tasks complete."""

    BROADCAST = "broadcast"
    """Cancel applies on next advertisement (up to 10s)."""

    NONE = "none"
    """Cancel is not supported for this Command kind."""


class CommandStatus(str, Enum):
    """Lifecycle status of a Command."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @classmethod
    def terminal_set(cls) -> frozenset[CommandStatus]:
        """Statuses from which a Command cannot transition further."""
        return frozenset({cls.COMPLETED, cls.PARTIAL, cls.FAILED, cls.CANCELLED})


class CommandKind(OpenVocabulary):
    """The semantic type of a Command."""

    SET_PROPERTY = "set_property"
    """Single property write targeting one device."""

    FIRMWARE_ROLLOUT = "firmware_rollout"
    """OTA firmware upgrade targeting a configured set of devices."""

    MULTICAST_FOTA = "multicast_fota"
    """A multicast FOTA campaign: enroll the chosen nodes, then broadcast one image until stopped."""

    MULTICAST_UPDATE = "multicast_update"
    """A multicast update: any mix of images and a bundle, each broadcast and applied in turn."""
    NETWORK_RENAME = "network_rename"
    """A Wi-SUN network rename: send every online node the new name, then wait for the switch."""

    NV_REPLAY = "nv_replay"
    """Non-volatile config replay on device reconnect."""

    IDENTIFY = "identify"
    """LED identification mode toggle on a single device."""

    CLI_PASSTHROUGH = "cli_passthrough"
    """Raw firmware CLI command dispatched through the mesh gateway."""

    ALARM_ACK = "alarm_ack"
    """Alarm acknowledgment write clearing an active or RTN alarm."""

    COMMISSION = "commission"
    """Multi-step commissioning workflow (calibration → NV write → verify)."""

    FLEET_SET_PROPERTIES = "fleet_set_properties"
    """Bulk allowlisted property write (e.g. tagctl.scan_en) across a device set."""
