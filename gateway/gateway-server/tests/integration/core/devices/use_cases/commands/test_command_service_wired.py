# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: the CommandService the composition root builds.

That the lifespan publishes it on app.state is checked statically in
tests/unit/api/composition/test_startup_assigns_bulk_event_log.py.
"""

from __future__ import annotations

import pytest

from src.core.observability.use_cases.command_ring import CommandRing
from src.core.observability.use_cases.device_event_ring import DeviceEventRing

pytestmark = pytest.mark.integration


class TestStartupSelfCheck:
    def test_startup_self_check_logs_warning_when_handler_missing(self, caplog: pytest.LogCaptureFixture) -> None:
        """_build_command_service must warn when expected handler kinds are absent."""
        import logging
        from unittest.mock import MagicMock

        from src.app import _build_command_service

        command_ring = CommandRing(capacity=100)
        device_event_ring = DeviceEventRing(capacity=100)

        with caplog.at_level(logging.WARNING, logger="src.app"):
            _build_command_service(
                command_service=None,
                command_ring=command_ring,
                device_event_ring=device_event_ring,
                command_status_port=MagicMock(),
                bulk_orchestrator=None,
                rollout_coordinator=MagicMock(),  # only FIRMWARE_ROLLOUT registered
                bulk_commissioning_service=None,
            )

        assert "missing handlers" in caplog.text or "self-check" in caplog.text


class TestPackHandlers:
    def _build(self, pack_handlers: list[tuple[str, dict[str, object]]]) -> object:
        from unittest.mock import MagicMock

        from src.app import _build_command_service

        return _build_command_service(
            command_service=None,
            command_ring=CommandRing(capacity=100),
            device_event_ring=DeviceEventRing(capacity=100),
            command_status_port=MagicMock(),
            bulk_orchestrator=None,
            rollout_coordinator=MagicMock(),
            bulk_commissioning_service=None,
            pack_handlers=pack_handlers,
        )

    def test_a_packs_handler_runs_its_kind(self) -> None:
        """A handler in a pack's ``command_handlers`` is the one the service dispatches to."""
        from src.core.observability.use_cases.event_kind import CommandKind
        from src.testing.command_handler import FakeCommandHandler

        handler = FakeCommandHandler()
        service = self._build([("probe", {CommandKind.IDENTIFY.value: handler})])

        assert service._handlers[CommandKind.IDENTIFY] is handler

    def test_the_bulk_orchestrator_gives_the_core_only_the_property_job(self) -> None:
        """With a bulk orchestrator the core runs FLEET_SET_PROPERTIES; every other job kind is a pack's."""
        from unittest.mock import MagicMock

        from src.app import _build_command_service
        from src.core.devices.use_cases.commands.handlers.property_job_handler import PropertyJobHandler
        from src.core.observability.use_cases.event_kind import CommandKind
        from src.testing.command_handler import FakeCommandHandler

        pack_handler = FakeCommandHandler()
        service = _build_command_service(
            command_service=None,
            command_ring=CommandRing(capacity=100),
            device_event_ring=DeviceEventRing(capacity=100),
            command_status_port=MagicMock(),
            bulk_orchestrator=MagicMock(),
            rollout_coordinator=None,
            bulk_commissioning_service=None,
            pack_handlers=[("probe", {CommandKind.IDENTIFY.value: pack_handler})],
        )

        assert isinstance(service._handlers[CommandKind.FLEET_SET_PROPERTIES], PropertyJobHandler)
        assert service._handlers[CommandKind.IDENTIFY] is pack_handler

    def test_a_pack_handling_a_core_kind_stops_startup(self) -> None:
        from src.composition.errors import PackConflictError
        from src.core.observability.use_cases.event_kind import CommandKind
        from src.testing.command_handler import FakeCommandHandler

        with pytest.raises(PackConflictError, match="firmware_rollout"):
            self._build([("probe", {CommandKind.FIRMWARE_ROLLOUT.value: FakeCommandHandler()})])
