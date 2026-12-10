# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CommandService — the single legal entry point for multi-target /
lifecycle command operations.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from src.core.devices.rules.command_summary_params import COMMAND_SUMMARY_PARAMS
from src.core.devices.use_cases.commands.command_errors import (
    CommandKindUnsupportedError,
    DuplicateCommandError,
    EmptyTargetSetError,
    InvalidSourceError,
)
from src.core.devices.use_cases.commands.command_handle import CancelResult, CommandHandle
from src.core.observability.use_cases.device_event import DeviceEvent
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
    EventKind,
    Outcome,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind

if TYPE_CHECKING:
    from uuid import UUID

    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_handler import CommandHandler
    from src.core.observability.use_cases.command_ring import CommandRing
    from src.core.observability.use_cases.device_event_ring import DeviceEventRing
    from src.core.observability.use_cases.source_taxonomy import SourceSubsystem

log = logging.getLogger(__name__)


class CommandService:
    """Single entry point for multi-target / lifecycle command operations.

    Call ``execute_command()`` once per wizard click or system threshold
    crossing. Call ``cancel()`` to route cancellation to the appropriate
    handler; idempotent on terminal commands.

    Handlers are registered at composition time; calling ``execute_command()``
    with an unregistered kind raises ``CommandKindUnsupportedError``.

    ``execute_command()`` is exception-safe: handler exceptions are caught,
    the Command is marked FAILED, a COMMAND_FAILED DeviceEvent is emitted,
    and a CommandHandle with ``initial_status=FAILED`` is returned. The
    caller does NOT need to wrap this in try/except — it returns rather
    than raising. CommandError subclasses (DuplicateCommandError,
    EmptyTargetSetError, etc.) DO propagate; route layers rely on the
    global domain exception handlers (registered in
    ``handler_registrations.py``) to map them to 400/409/503.

    ``cancel()`` is idempotent: calling on a terminal Command returns
    ``CancelResult(cancelled=False)`` without side effects.

    A command whose handler is fleet-scoped (``CommandHandler.fleet_scoped``)
    is exempt from the non-empty ``target_set`` requirement: it emits a single
    ``fleet`` DeviceEvent and broadcasts its effect at the mesh layer.

    """

    def __init__(
        self,
        handlers: dict[CommandKind, CommandHandler],
        command_ring: CommandRing,
        device_event_ring: DeviceEventRing,
    ) -> None:
        self._handlers = dict(handlers)
        self._command_ring = command_ring
        self._device_event_ring = device_event_ring

    def execute_command(self, command: Command) -> CommandHandle:
        """Validate, register, and dispatch a Command.

        On handler exception: Command is marked FAILED, a COMMAND_FAILED
        DeviceEvent is emitted, and a CommandHandle with initial_status=FAILED
        is returned. Callers do not need to catch handler exceptions; they
        read ``handle.initial_status`` to decide HTTP status.

        Raises CommandError subclasses (CommandKindUnsupportedError,
        DuplicateCommandError, EmptyTargetSetError, InvalidSourceError) for
        invalid input — these are caller bugs and propagate to the global
        domain exception handler chain.
        """
        self._validate(command)
        self._command_ring.append(command)
        self._emit_command_issued(command)
        handler = self._handlers[command.kind]
        try:
            return handler.execute(command)
        except Exception as exc:
            log.exception(
                "Handler raised during execute_command; marking Command FAILED",
                extra={"command_id": str(command.command_id), "kind": command.kind.value},
            )
            existing = self._command_ring.get_by_id(command.command_id)
            if existing is not None:
                self._command_ring.update(
                    replace(
                        existing,
                        status=CommandStatus.FAILED,
                        finished_at=datetime.now(tz=UTC),
                        message=f"handler raised: {exc!s}",
                    )
                )
            self._emit_failure_event(command, str(exc))
            return CommandHandle(
                command_id=command.command_id,
                initial_status=CommandStatus.FAILED,
                accepted_at=datetime.now(tz=UTC),
            )

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> CancelResult:
        command = self._command_ring.get_by_id(command_id)
        if command is None:
            return CancelResult(
                cancelled=False,
                contract=CancellationContract.NONE,
                message="command not found or expired",
            )
        if command.status in CommandStatus.terminal_set():
            return CancelResult(
                cancelled=False,
                contract=command.cancellation_contract,
                message=f"command already terminal ({command.status.value})",
            )

        handler = self._handlers.get(command.kind)
        if handler is None:
            return CancelResult(
                cancelled=False,
                contract=CancellationContract.NONE,
                message=f"no handler for kind {command.kind.value!r}",
            )

        try:
            ok = handler.cancel(command_id, actor=actor)
        except Exception as exc:
            log.exception(
                "Handler raised during cancel; treating as failed",
                extra={"command_id": str(command_id)},
            )
            return CancelResult(
                cancelled=False,
                contract=command.cancellation_contract,
                message=f"handler raised: {exc!s}",
            )

        if not ok:
            return CancelResult(
                cancelled=False,
                contract=command.cancellation_contract,
                message="handler reported cancel did not apply",
            )

        existing = self._command_ring.get_by_id(command_id)
        if existing is not None and existing.status in CommandStatus.terminal_set():
            # Command transitioned to terminal during handler.cancel() — don't overwrite it.
            return CancelResult(
                cancelled=False,
                contract=command.cancellation_contract,
                message="command transitioned to terminal during cancel",
            )
        if existing is not None:
            self._command_ring.update(
                replace(existing, status=CommandStatus.CANCELLED, finished_at=datetime.now(tz=UTC))
            )
        self._emit_command_cancelled(command)
        return CancelResult(
            cancelled=True,
            contract=command.cancellation_contract,
            message=None,
        )

    def get_command(self, command_id: UUID) -> Command | None:
        return self._command_ring.get_by_id(command_id)

    def find_active_command(
        self,
        *,
        kind: CommandKind,
        source_subsystem: SourceSubsystem,
    ) -> UUID | None:
        terminal = CommandStatus.terminal_set()
        for cmd in self._command_ring.get_recent(limit=1000):
            if cmd.kind != kind:
                continue
            if cmd.source_subsystem != source_subsystem:
                continue
            if cmd.status in terminal:
                continue
            return cmd.command_id
        return None

    def _validate(self, command: Command) -> None:
        if command.kind not in self._handlers:
            raise CommandKindUnsupportedError(f"No handler registered for command kind {command.kind.value!r}")
        if self._command_ring.get_by_id(command.command_id) is not None:
            raise DuplicateCommandError(f"Command {command.command_id} already exists in ring")
        if not command.target_set and not getattr(self._handlers[command.kind], "fleet_scoped", False):
            raise EmptyTargetSetError(f"Command kind {command.kind.value!r} requires non-empty target_set")
        if command.source_kind in (SourceKind.SYSTEM, SourceKind.SYNC) and (
            command.source_actor is not None or command.client_ip is not None or command.auth_source is not None
        ):
            raise InvalidSourceError(
                "operator attribution (source_actor/client_ip/auth_source) must be None "
                f"for source_kind {command.source_kind.value}"
            )

    def _emit_command_event(
        self,
        command: Command,
        *,
        event_kind: EventKind,
        outcome: Outcome,
        message: str | None,
    ) -> None:
        """Emit one DeviceEvent per target (or a single ``fleet`` event for fleet-scoped kinds).

        Centralised emission helper used by execute_command (COMMAND_ISSUED),
        the failure path (COMMAND_FAILED), and cancel (COMMAND_CANCELLED).
        Any exception raised by the device_event_ring is logged and swallowed —
        emission failures must never break the Command lifecycle.

        ``value`` names the command: its kind, its targets, and the parameters
        the packs declare say what it asks for (``COMMAND_SUMMARY_PARAMS``,
        each ``None`` for a command that does not carry it). Without it a per-target event
        says only that *some* command touched a device, and a reader of the
        event log cannot tell a mode change from a firmware update. The rest of
        ``parameters`` stays off the event: an event is logged and shipped, and
        a rollout's parameters are not small. Every per-target event shares the
        one summary dict and the command's own target tuple, so a 200-device
        command costs one summary, not 200.
        """
        request_id = f"cmd:{command.command_id}"
        targets = command.target_set or ("fleet",)
        summary = {
            "command_kind": command.kind.value,
            "targets": command.target_set,
            **{name: command.parameters.get(name) for name in COMMAND_SUMMARY_PARAMS.names},
        }
        for target in targets:
            try:
                self._device_event_ring.append(
                    DeviceEvent(
                        event_id=uuid4(),
                        timestamp=datetime.now(tz=UTC),
                        device_id=target,
                        event_kind=event_kind,
                        feature_set=None,
                        property_name=None,
                        value=summary,
                        previous_value=None,
                        source_kind=command.source_kind,
                        source_subsystem=command.source_subsystem,
                        source_actor=command.source_actor,
                        request_id=request_id,
                        outcome=outcome,
                        message=message,
                        client_ip=command.client_ip,
                        auth_source=command.auth_source,
                    )
                )
            except Exception:  # noqa: BLE001
                log.warning(
                    "DeviceEventRing.append raised; continuing command lifecycle",
                    exc_info=True,
                    extra={
                        "command_id": str(command.command_id),
                        "event_kind": event_kind.value,
                        "target": target,
                    },
                )

    def _emit_command_issued(self, command: Command) -> None:
        self._emit_command_event(command, event_kind=EventKind.COMMAND_ISSUED, outcome=Outcome.PENDING, message=None)

    def _emit_failure_event(self, command: Command, error_msg: str) -> None:
        self._emit_command_event(
            command,
            event_kind=EventKind.COMMAND_FAILED,
            outcome=Outcome.ERROR,
            message=f"handler raised: {error_msg}",
        )

    def _emit_command_cancelled(self, command: Command) -> None:
        self._emit_command_event(
            command, event_kind=EventKind.COMMAND_CANCELLED, outcome=Outcome.CANCELLED, message=None
        )
