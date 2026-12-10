# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Enumeration types for nodes feature."""

from __future__ import annotations

from enum import Enum

from src.core.shared.vocabularies import OpenVocabulary


class NodeStatusEnum(str, Enum):
    """Node status for UI display."""

    ALARM = "alarm"
    RTN = "rtn"
    ACKNOWLEDGED = "acknowledged"
    NORMAL = "normal"
    OFFLINE = "offline"
    ONLINE = "online"
    PENDING = "pending"


class AlarmType(OpenVocabulary):
    """Alarm type enumeration for node alarms."""

    HIGH_TEMP = "high_temperature"
    LOW_BATTERY = "low_battery"
    OFFLINE = "offline"
    SENSOR_FAILURE = "sensor_failure"
    SAFETY_SWITCH = "safety_switch"
    SENSOR_OFFLINE = "sensor_offline"
    BUS_FAULT = "bus_fault"
    APP_FAILURE = "app_failure"


class AlarmCausality(str, Enum):
    """What triggered an alarm."""

    THRESHOLD = "threshold"
    RATE = "rate"
    BOTH = "both"
    SENSOR_ERROR = "sensor_error"
    BINARY = "binary"
    UNKNOWN = "unknown"


class SyncStatusEnum(str, Enum):
    """Sync status for a property between digital twin and physical device.

    The wire half of ``SyncStatus`` — the two must stay in step, which
    ``tests/unit/core/devices/test_sync_status_parity.py`` asserts.

    For a persistent (RW_NV) property there are three states and no machine:
    ``PENDING`` until the device echoes the value back, ``SYNCED`` once it does,
    ``OFFLINE`` while there is nobody to send to. The desired value rides every
    poll until it is echoed. There is no terminal give-up state and no attempt
    ceiling, because the gateway cannot tell a lost write from a lost response
    from a device that changed the value itself — and all three call for the
    same next action.

    ``SENT`` and ``ERROR`` are the one-shot (RW, non-persistent) vocabulary,
    which keeps its fail-fast lifecycle.
    """

    SYNCED = "synced"  # Device confirmed value matches requested
    PENDING = "pending"  # Written and unconfirmed; rides every poll until echoed
    SENT = "sent"  # One-shot: dispatched, awaiting the verdict
    ERROR = "error"  # One-shot: not delivered
    OFFLINE = "offline"  # Device went offline before sync completed


class ConfirmationStatus(str, Enum):
    """Whether one bulk-job target has echoed the commanded value back.

    A bulk task completes when the write is *accepted* into the twin; this is
    the other half — whether the device confirmed it on a later poll. Folded
    per device from the twin's per-property sync states by
    ``rules/bulk_job_confirmation.py``.
    """

    CONFIRMED = "confirmed"  # Every commanded property's reported value matches
    AWAITING_ECHO = "awaiting_echo"  # Accepted; device has not reported the new value yet
    QUEUED_OFFLINE = "queued_offline"  # Parked in nv_config; applies on reconnect
    DIVERGED = "diverged"  # Sync error or Twin Wins drift — will not land unaided
    NOT_DISPATCHED = "not_dispatched"  # Dispatch itself failed/was cancelled; nothing to confirm


class ConfirmationPhase(str, Enum):
    """Job-level rollup of target confirmation — the UI's stop condition.

    Separate from ``JobStatus`` on purpose: job status describes dispatch (and
    stays the contract existing consumers read), while this describes whether
    the fleet actually reports the commanded state.
    """

    DISPATCHING = "dispatching"  # At least one task not yet accepted
    CONFIRMING = "confirming"  # All accepted; at least one echo outstanding
    CONFIRMED = "confirmed"  # Every dispatched target echoed the command
    PARTIAL_CONFIRMED = "partial_confirmed"  # Terminal with residue (offline/diverged/failed)
