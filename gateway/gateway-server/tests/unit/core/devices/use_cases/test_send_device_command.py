# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the send_device_command use case — CLI passthrough audit.

The raw ``/cmd`` channel bypasses CommandService and the property system, so this
use case is the sole attribution record for a firmware CLI verb. These tests pin
the behavior the audit attribution of firmware CLI verbs depends on: one operator-attributed
``COMMAND_ISSUED`` DeviceEvent on success (``outcome=SENT``) and on failure
(``outcome=ERROR``, original exception re-raised), and nothing emitted without a sink.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.commands.send_device_command import send_device_command
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.testing.sync_event_port import RecordingSyncEventPort

pytestmark = pytest.mark.unit

_DEVICE = "AA:BB:CC:DD:EE:FF"


def _mesh(output: str = "fw output") -> MagicMock:
    mesh = MagicMock()
    mesh.send_command = AsyncMock(return_value=output)
    return mesh


async def test_success_emits_attributed_command_issued() -> None:
    """A successful CLI command emits one SENT, operator-attributed event and
    returns the firmware output + duration."""
    sink = RecordingSyncEventPort()

    output, duration_ms = await send_device_command(
        _DEVICE,
        "version",
        _mesh("v1.2.3"),
        event_sink=sink,
        source_actor="alice",
        client_ip="10.0.2.37",
        auth_source="cloud",
        request_id="req-1",
    )

    assert output == "v1.2.3"
    assert isinstance(duration_ms, int)
    assert len(sink.emitted) == 1
    ev = sink.emitted[0]
    assert ev["event_kind"] is EventKind.COMMAND_ISSUED
    assert ev["source_kind"] is SourceKind.OPERATOR
    assert ev["source_subsystem"] is SourceSubsystem.CLI_PASSTHROUGH
    assert ev["outcome"] is Outcome.SENT
    assert ev["device_id"] == _DEVICE
    # The CLI string rides in `value` so audit.command_issued consumers surface it.
    assert ev["feature_set"] == "cli"
    assert ev["property_name"] == "command"
    assert ev["value"] == "version"
    assert ev["source_actor"] == "alice"
    assert ev["client_ip"] == "10.0.2.37"
    assert ev["auth_source"] == "cloud"
    assert ev["request_id"] == "req-1"


async def test_failure_emits_error_event_and_reraises() -> None:
    """A mesh failure emits an ERROR event (command preserved) and re-raises the
    original exception unchanged — so the existing HTTP error mapping is intact."""
    sink = RecordingSyncEventPort()
    mesh = MagicMock()
    mesh.send_command = AsyncMock(side_effect=RuntimeError("boom"))

    with pytest.raises(RuntimeError, match="boom"):
        await send_device_command(
            _DEVICE,
            "mot drv 3",
            mesh,
            event_sink=sink,
            source_actor="bob",
            client_ip="10.0.0.9",
            auth_source="session",
            request_id="req-2",
        )

    assert len(sink.emitted) == 1
    ev = sink.emitted[0]
    assert ev["outcome"] is Outcome.ERROR
    assert ev["event_kind"] is EventKind.COMMAND_ISSUED
    assert ev["source_subsystem"] is SourceSubsystem.CLI_PASSTHROUGH
    assert ev["value"] == "mot drv 3"
    assert "boom" in (ev["message"] or "")
    assert ev["source_actor"] == "bob"


async def test_no_sink_emits_nothing_and_passes_through() -> None:
    """Without a sink the use case is a pure passthrough (off-request callers)."""
    output, duration_ms = await send_device_command(_DEVICE, "version", _mesh("ok"))

    assert output == "ok"
    assert isinstance(duration_ms, int)


async def test_no_sink_still_reraises_on_failure() -> None:
    """No sink must not swallow the mesh exception."""
    mesh = MagicMock()
    mesh.send_command = AsyncMock(side_effect=RuntimeError("down"))

    with pytest.raises(RuntimeError, match="down"):
        await send_device_command(_DEVICE, "version", mesh)
