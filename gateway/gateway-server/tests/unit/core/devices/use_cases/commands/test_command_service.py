# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for CommandService: running, validating, cancelling and finding commands, and the events it emits."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.devices.rules.command_summary_params import COMMAND_SUMMARY_PARAMS, CommandSummaryParams
from src.core.devices.use_cases.commands.command import Command
from src.core.devices.use_cases.commands.command_errors import (
    CommandKindUnsupportedError,
    DuplicateCommandError,
    EmptyTargetSetError,
    InvalidSourceError,
)
from src.core.devices.use_cases.commands.command_service import CommandService
from src.core.observability.use_cases.command_ring import CommandRing
from src.core.observability.use_cases.device_event_ring import DeviceEventRing
from src.core.observability.use_cases.event_kind import (
    CancellationContract,
    CommandKind,
    CommandStatus,
    EventKind,
)
from src.core.observability.use_cases.source_taxonomy import (
    SourceKind,
    SourceSubsystem,
)
from src.testing.command_handler import FakeCommandHandler


def _make_command(
    *,
    kind: CommandKind = CommandKind.FLEET_SET_PROPERTIES,
    target_set: tuple[str, ...] = ("aa:bb:cc:dd:ee:ff",),
    source_kind: SourceKind = SourceKind.OPERATOR,
    source_subsystem: SourceSubsystem = SourceSubsystem.FLEET_WIZARD,
) -> Command:
    return Command(
        command_id=uuid4(),
        created_at=datetime.now(tz=UTC),
        finished_at=None,
        kind=kind,
        source_kind=source_kind,
        source_subsystem=source_subsystem,
        source_actor=None,
        target_set=tuple(target_set),
        parameters={},
        status=CommandStatus.PENDING,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=None,
    )


def _make_service(
    handler_map: dict[CommandKind, FakeCommandHandler] | None = None,
) -> CommandService:
    if handler_map is None:
        handler_map = {CommandKind.FLEET_SET_PROPERTIES: FakeCommandHandler()}
    return CommandService(
        handlers=handler_map,
        command_ring=CommandRing(capacity=1000),
        device_event_ring=DeviceEventRing(capacity=1000),
    )


class TestExecuteCommand:
    def test_appends_command_to_ring(self) -> None:
        service = _make_service()
        cmd = _make_command()

        service.execute_command(cmd)

        stored = service._command_ring.get_by_id(cmd.command_id)
        assert stored is not None
        assert stored.command_id == cmd.command_id

    def test_dispatches_to_correct_handler(self) -> None:
        handler = FakeCommandHandler()
        service = _make_service({CommandKind.FLEET_SET_PROPERTIES: handler})
        cmd = _make_command()

        service.execute_command(cmd)

        assert len(handler.execute_calls) == 1
        assert handler.execute_calls[0].command_id == cmd.command_id

    def test_emits_command_issued_per_target(self) -> None:
        service = _make_service()
        cmd = _make_command(target_set=("d1", "d2", "d3"))

        service.execute_command(cmd)

        events = service._device_event_ring.get_recent(limit=10)
        cmd_issued = [e for e in events if e.event_kind == EventKind.COMMAND_ISSUED]
        assert len(cmd_issued) == 3
        device_ids = {e.device_id for e in cmd_issued}
        assert device_ids == {"d1", "d2", "d3"}

    def test_command_events_name_the_command_and_its_targets(self) -> None:
        """A per-target event must say what was asked, not only that something was."""
        service = _make_service()
        cmd = replace(
            _make_command(target_set=("d1", "d2")),
            parameters={"level": "HIGH", "timeout_sec": 3600},
        )

        service.execute_command(cmd)

        events = service._device_event_ring.get_recent(limit=10)
        issued = [e for e in events if e.event_kind == EventKind.COMMAND_ISSUED]
        assert {id(e.value) for e in issued} == {id(issued[0].value)}  # one shared summary
        # The core declares no summary parameters: the rest of ``parameters`` stays off.
        assert issued[0].value == {"command_kind": "fleet_set_properties", "targets": ("d1", "d2")}

    def test_command_events_name_the_parameters_the_packs_declare(self) -> None:
        """Each declared parameter is named in order, ``None`` when the command lacks it."""
        COMMAND_SUMMARY_PARAMS.install(["level", "profile"])
        try:
            service = _make_service()
            cmd = replace(
                _make_command(target_set=("d1",)),
                parameters={"level": "HIGH", "timeout_sec": 3600},
            )

            service.execute_command(cmd)

            events = service._device_event_ring.get_recent(limit=10)
            issued = [e for e in events if e.event_kind == EventKind.COMMAND_ISSUED]
            value = issued[0].value
            assert value is not None
            assert list(value.items()) == [
                ("command_kind", "fleet_set_properties"),
                ("targets", ("d1",)),
                ("level", "HIGH"),
                ("profile", None),
            ]
        finally:
            COMMAND_SUMMARY_PARAMS.reset()

    def test_summary_params_refuse_a_repeat_or_a_summary_key(self) -> None:
        params = CommandSummaryParams()
        params.install(["level"])
        with pytest.raises(ValueError, match="more than once"):
            params.install(["profile", "profile"])
        with pytest.raises(ValueError, match="own keys"):
            params.install(["targets"])
        assert params.names == ("level",)  # a refused install leaves the last one

    def test_fleet_scoped_command_emits_single_event(self) -> None:
        service = _make_service({CommandKind.NETWORK_RENAME: FakeCommandHandler(fleet_scoped=True)})
        cmd = _make_command(kind=CommandKind.NETWORK_RENAME, target_set=())

        service.execute_command(cmd)

        events = service._device_event_ring.get_recent(limit=10)
        cmd_issued = [e for e in events if e.event_kind == EventKind.COMMAND_ISSUED]
        assert len(cmd_issued) == 1
        assert cmd_issued[0].device_id == "fleet"

    def test_returns_handle_from_handler(self) -> None:
        service = _make_service()
        cmd = _make_command()

        handle = service.execute_command(cmd)

        assert handle.command_id == cmd.command_id
        assert handle.initial_status == CommandStatus.IN_PROGRESS


class TestExecuteCommandValidation:
    def test_raises_when_handler_missing(self) -> None:
        service = _make_service({})
        cmd = _make_command()

        with pytest.raises(CommandKindUnsupportedError):
            service.execute_command(cmd)

    def test_raises_on_duplicate_command_id(self) -> None:
        service = _make_service()
        cmd = _make_command()
        service.execute_command(cmd)

        with pytest.raises(DuplicateCommandError):
            service.execute_command(cmd)

    def test_raises_on_empty_target_set_for_non_fleet_kind(self) -> None:
        service = _make_service()
        cmd = _make_command(target_set=())

        with pytest.raises(EmptyTargetSetError):
            service.execute_command(cmd)

    def test_fleet_scoped_kinds_allow_empty_target_set(self) -> None:
        service = _make_service({CommandKind.NETWORK_RENAME: FakeCommandHandler(fleet_scoped=True)})
        cmd = _make_command(kind=CommandKind.NETWORK_RENAME, target_set=())

        service.execute_command(cmd)  # should NOT raise

    def test_the_handler_not_the_kind_decides_fleet_scope(self) -> None:
        # A kind whose handler is not fleet-scoped needs targets, whatever its
        # name; one whose handler is may run with none.
        unscoped = _make_service({CommandKind.NETWORK_RENAME: FakeCommandHandler()})
        with pytest.raises(EmptyTargetSetError):
            unscoped.execute_command(_make_command(kind=CommandKind.NETWORK_RENAME, target_set=()))
        scoped = _make_service({CommandKind.FLEET_SET_PROPERTIES: FakeCommandHandler(fleet_scoped=True)})
        scoped.execute_command(_make_command(target_set=()))  # should NOT raise

    def test_a_network_rename_with_no_device_online_is_allowed(self) -> None:
        # A rename with nobody online has nobody to send to, and still has to
        # run: it goes straight to waiting for the switch.
        service = _make_service({CommandKind.NETWORK_RENAME: FakeCommandHandler(fleet_scoped=True)})
        cmd = _make_command(kind=CommandKind.NETWORK_RENAME, target_set=())

        service.execute_command(cmd)  # should NOT raise

    def test_raises_on_invalid_source_system_with_actor(self) -> None:
        service = _make_service()
        cmd = replace(
            _make_command(source_kind=SourceKind.SYSTEM, source_subsystem=SourceSubsystem.BULK_JOB_ORCHESTRATOR),
            source_actor="alice",
        )

        with pytest.raises(InvalidSourceError):
            service.execute_command(cmd)


class TestHandlerExceptionIsolation:
    def test_handler_raises_marks_command_failed(self) -> None:
        handler = FakeCommandHandler(execute_raises=RuntimeError("simulated"))
        service = _make_service({CommandKind.FLEET_SET_PROPERTIES: handler})
        cmd = _make_command()

        handle = service.execute_command(cmd)  # must NOT raise

        assert handle.command_id == cmd.command_id
        assert handle.initial_status == CommandStatus.FAILED
        stored = service._command_ring.get_by_id(cmd.command_id)
        assert stored is not None
        assert stored.status == CommandStatus.FAILED
        assert "simulated" in (stored.message or "")


class TestCancel:
    def test_returns_false_when_command_not_in_ring(self) -> None:
        service = _make_service()
        random_id = uuid4()

        result = service.cancel(random_id)

        assert result.cancelled is False
        assert result.contract == CancellationContract.NONE
        assert "not found" in (result.message or "").lower()

    def test_returns_false_when_command_terminal(self) -> None:
        service = _make_service()
        cmd = _make_command()
        service.execute_command(cmd)
        existing = service._command_ring.get_by_id(cmd.command_id)
        service._command_ring.update(
            replace(existing, status=CommandStatus.COMPLETED, finished_at=datetime.now(tz=UTC))
        )

        result = service.cancel(cmd.command_id)

        assert result.cancelled is False
        assert "terminal" in (result.message or "").lower()

    def test_dispatches_to_handler_cancel(self) -> None:
        handler = FakeCommandHandler()
        service = _make_service({CommandKind.FLEET_SET_PROPERTIES: handler})
        cmd = _make_command()
        service.execute_command(cmd)

        result = service.cancel(cmd.command_id)

        assert result.cancelled is True
        assert result.contract == cmd.cancellation_contract
        assert handler.cancel_calls == [cmd.command_id]

    def test_handler_returns_false_does_not_mutate_ring(self) -> None:
        handler = FakeCommandHandler(cancel_return=False)
        service = _make_service({CommandKind.FLEET_SET_PROPERTIES: handler})
        cmd = _make_command()
        service.execute_command(cmd)
        before = service._command_ring.get_by_id(cmd.command_id)

        result = service.cancel(cmd.command_id)

        assert result.cancelled is False
        after = service._command_ring.get_by_id(cmd.command_id)
        assert after.status == before.status

    def test_successful_cancel_emits_command_cancelled_event(self) -> None:
        service = _make_service()
        cmd = _make_command()
        service.execute_command(cmd)
        service._device_event_ring.clear()

        service.cancel(cmd.command_id)

        events = service._device_event_ring.get_recent(limit=10)
        cancelled = [e for e in events if e.event_kind == EventKind.COMMAND_CANCELLED]
        assert len(cancelled) == 1


class TestFindActiveCommand:
    def test_returns_none_when_no_match(self) -> None:
        service = _make_service()

        result = service.find_active_command(
            kind=CommandKind.NETWORK_RENAME,
            source_subsystem=SourceSubsystem.WISUN_CARD,
        )

        assert result is None

    def test_returns_most_recent_matching_non_terminal(self) -> None:
        service = _make_service({CommandKind.NETWORK_RENAME: FakeCommandHandler(fleet_scoped=True)})
        older = _make_command(
            kind=CommandKind.NETWORK_RENAME,
            target_set=(),
            source_subsystem=SourceSubsystem.WISUN_CARD,
        )
        service.execute_command(older)
        existing = service._command_ring.get_by_id(older.command_id)
        service._command_ring.update(
            replace(existing, status=CommandStatus.COMPLETED, finished_at=datetime.now(tz=UTC))
        )
        newer = _make_command(
            kind=CommandKind.NETWORK_RENAME,
            target_set=(),
            source_subsystem=SourceSubsystem.WISUN_CARD,
        )
        service.execute_command(newer)

        result = service.find_active_command(
            kind=CommandKind.NETWORK_RENAME,
            source_subsystem=SourceSubsystem.WISUN_CARD,
        )

        assert result == newer.command_id

    def test_ignores_other_kinds(self) -> None:
        service = _make_service()
        cmd = _make_command()
        service.execute_command(cmd)

        result = service.find_active_command(
            kind=CommandKind.NETWORK_RENAME,
            source_subsystem=SourceSubsystem.WISUN_CARD,
        )

        assert result is None


class _BrokenAppendRing:
    """DeviceEventRing stub whose append always raises."""

    def append(self, event: object) -> None:
        raise RuntimeError("simulated ring failure")

    def get_recent(self, **_kwargs: object) -> list:  # type: ignore[return]
        return []

    def get_device_events(self, **_kwargs: object) -> list:  # type: ignore[return]
        return []

    def get_events_for_request_id(self, _request_id: str) -> list:
        return []

    def get_stats(self) -> dict:
        return {}

    def clear(self) -> None:
        pass

    def __len__(self) -> int:
        return 0


class TestEmissionIsolation:
    def test_emit_command_issued_swallows_ring_append_exception(self, caplog: pytest.LogCaptureFixture) -> None:
        broken_ring = _BrokenAppendRing()
        service = CommandService(
            handlers={CommandKind.FLEET_SET_PROPERTIES: FakeCommandHandler()},
            command_ring=CommandRing(capacity=1000),
            device_event_ring=broken_ring,  # type: ignore[arg-type]
        )
        cmd = _make_command()
        # Must NOT raise despite the ring failing on append
        handle = service.execute_command(cmd)
        assert handle.command_id == cmd.command_id
        assert "DeviceEventRing.append raised" in caplog.text


class TestExecuteCommandFailurePath:
    def test_handler_exception_emits_command_failed_event_kind(self) -> None:
        handler = FakeCommandHandler(execute_raises=RuntimeError("simulated"))
        service = _make_service({CommandKind.FLEET_SET_PROPERTIES: handler})
        cmd = _make_command()

        service.execute_command(cmd)  # must NOT raise

        emitted = service._device_event_ring.get_recent(limit=100)
        failure_events = [e for e in emitted if e.event_kind == EventKind.COMMAND_FAILED]
        assert len(failure_events) >= 1
        assert all(e.outcome.value == "error" for e in failure_events)
        assert all(e.request_id == f"cmd:{cmd.command_id}" for e in failure_events)


class _CompletingDuringCancelHandler:
    """Simulates a handler whose cancel() races with a status_port.transition(COMPLETED).

    When cancel() is called, it immediately marks the command COMPLETED in the ring
    before returning True — modelling the race where an async engine resolves the
    command just as a cancel request arrives.
    """

    def __init__(self, ring: CommandRing) -> None:
        self._ring = ring

    def execute(self, command: Command) -> object:
        from src.core.devices.use_cases.commands.command_handle import CommandHandle

        return CommandHandle(
            command_id=command.command_id,
            initial_status=CommandStatus.IN_PROGRESS,
            accepted_at=datetime.now(tz=UTC),
        )

    def cancel(self, command_id: object, *, actor: str | None = None) -> bool:
        existing = self._ring.get_by_id(command_id)  # type: ignore[arg-type]
        if existing is not None:
            self._ring.update(replace(existing, status=CommandStatus.COMPLETED, finished_at=datetime.now(tz=UTC)))
        return True


def _make_service_with_completing_handler_during_cancel() -> tuple[
    CommandService, CommandRing, _CompletingDuringCancelHandler
]:
    ring = CommandRing(capacity=1000)
    handler = _CompletingDuringCancelHandler(ring)
    service = CommandService(
        handlers={CommandKind.FLEET_SET_PROPERTIES: handler},  # type: ignore[dict-item]
        command_ring=ring,
        device_event_ring=DeviceEventRing(capacity=1000),
    )
    return service, ring, handler


class TestCancelTerminalRaceCondition:
    def test_cancel_does_not_overwrite_terminal_status_set_during_handler_call(self) -> None:
        """handler.cancel() marks the command COMPLETED before returning True;
        CommandService must NOT then overwrite COMPLETED with CANCELLED."""
        service, ring, _ = _make_service_with_completing_handler_during_cancel()
        cmd = _make_command()
        service.execute_command(cmd)

        result = service.cancel(cmd.command_id)

        stored = ring.get_by_id(cmd.command_id)
        assert stored is not None
        assert stored.status == CommandStatus.COMPLETED
        assert result.cancelled is False


class _RaisingCancelHandler:
    """CommandHandler stub whose cancel() always raises RuntimeError."""

    def execute(self, command: Command) -> object:
        from src.core.devices.use_cases.commands.command_handle import CommandHandle

        return CommandHandle(
            command_id=command.command_id,
            initial_status=CommandStatus.IN_PROGRESS,
            accepted_at=datetime.now(tz=UTC),
        )

    def cancel(self, command_id: object, *, actor: str | None = None) -> bool:
        raise RuntimeError("simulated cancel failure")


def _make_service_with_raising_cancel_handler() -> tuple[CommandService, CommandRing, _RaisingCancelHandler]:
    ring = CommandRing(capacity=1000)
    handler = _RaisingCancelHandler()
    service = CommandService(
        handlers={CommandKind.FLEET_SET_PROPERTIES: handler},  # type: ignore[dict-item]
        command_ring=ring,
        device_event_ring=DeviceEventRing(capacity=1000),
    )
    return service, ring, handler


class TestCancelHandlerRaises:
    def test_cancel_does_not_re_raise_handler_exception_and_returns_false_result(self) -> None:
        """handler.cancel() raises RuntimeError; CommandService must absorb it and
        return CancelResult(cancelled=False) without mutating the ring."""
        service, ring, _ = _make_service_with_raising_cancel_handler()
        cmd = _make_command()
        service.execute_command(cmd)

        result = service.cancel(cmd.command_id)  # must NOT raise

        assert result.cancelled is False
        assert "handler raised" in (result.message or "")
        stored = ring.get_by_id(cmd.command_id)
        assert stored is not None
        assert stored.status != CommandStatus.CANCELLED


class TestGetCommand:
    def test_returns_stored_command(self) -> None:
        service = _make_service()
        cmd = _make_command()
        service._command_ring.append(cmd)

        result = service.get_command(cmd.command_id)

        assert result is not None
        assert result.command_id == cmd.command_id

    def test_returns_none_for_unknown_id(self) -> None:
        service = _make_service()

        assert service.get_command(uuid4()) is None


@pytest.mark.parametrize(
    "terminal_status", [CommandStatus.FAILED, CommandStatus.CANCELLED, CommandStatus.COMPLETED, CommandStatus.PARTIAL]
)
class TestCancelIdempotency:
    def test_cancel_returns_false_for_terminal_command(self, terminal_status: CommandStatus) -> None:
        """cancel() on an already-terminal command must be idempotent: return
        CancelResult(cancelled=False) without touching the ring or the handler."""
        service = _make_service()
        cmd = _make_command()
        service.execute_command(cmd)
        existing = service._command_ring.get_by_id(cmd.command_id)
        service._command_ring.update(replace(existing, status=terminal_status, finished_at=datetime.now(tz=UTC)))

        result = service.cancel(cmd.command_id)

        assert result.cancelled is False
        assert "terminal" in (result.message or "").lower()
        stored = service._command_ring.get_by_id(cmd.command_id)
        assert stored is not None
        assert stored.status == terminal_status
