# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's command handlers join the core's, and a kind with two handlers stops startup.

Once the command service is built, every pack that asked for it gets it.
"""

import logging

import pytest

from src.composition.contract import PackServices
from src.composition.errors import PackConflictError
from src.composition.pack_commands import hand_over_command_service, merge_command_handlers
from src.core.observability.use_cases.event_kind import CommandKind
from src.testing.command_handler import FakeCommandHandler


def test_a_packs_handler_joins_the_cores_under_its_kind() -> None:
    core, pack = FakeCommandHandler(), FakeCommandHandler()

    merged = merge_command_handlers(
        {CommandKind.FIRMWARE_ROLLOUT: core}, [("probe", {CommandKind.IDENTIFY.value: pack})]
    )

    assert merged == {CommandKind.FIRMWARE_ROLLOUT: core, CommandKind.IDENTIFY: pack}
    assert all(isinstance(kind, CommandKind) for kind in merged)


def test_a_kind_the_core_handles_cannot_be_handled_by_a_pack() -> None:
    with pytest.raises(PackConflictError) as raised:
        merge_command_handlers(
            {CommandKind.FIRMWARE_ROLLOUT: FakeCommandHandler()},
            [("probe", {CommandKind.FIRMWARE_ROLLOUT: FakeCommandHandler()})],
        )

    assert raised.value.clashes == ("command kind 'firmware_rollout' is handled by the core and probe",)


def test_two_packs_handling_one_kind_are_both_named() -> None:
    with pytest.raises(PackConflictError) as raised:
        merge_command_handlers(
            {},
            [
                ("first", {CommandKind.IDENTIFY: FakeCommandHandler()}),
                ("second", {CommandKind.IDENTIFY: FakeCommandHandler()}),
            ],
        )

    assert raised.value.clashes == ("command kind 'identify' is handled by first and second",)


def test_a_key_that_is_no_command_kind_stops_startup() -> None:
    with pytest.raises(PackConflictError, match="'no_such_kind', which is no command kind"):
        merge_command_handlers({}, [("probe", {"no_such_kind": FakeCommandHandler()})])


def test_with_no_pack_handlers_the_cores_are_unchanged() -> None:
    core = {CommandKind.FIRMWARE_ROLLOUT: FakeCommandHandler()}

    assert merge_command_handlers(core, [("probe", {})]) == core


def test_every_pack_that_asks_gets_the_command_service_in_pack_order() -> None:
    seen: list[tuple[str, object]] = []
    service = object()
    built = [
        ("a", PackServices(on_command_service=[lambda cs: seen.append(("a", cs))])),
        ("b", PackServices()),
        ("c", PackServices(on_command_service=[lambda cs: seen.append(("c", cs))])),
    ]

    hand_over_command_service(built, service)

    assert seen == [("a", service), ("c", service)]


def test_a_callback_that_raises_is_logged_and_the_rest_still_run(caplog: pytest.LogCaptureFixture) -> None:
    seen: list[str] = []

    def broken(_: object) -> None:
        raise RuntimeError("no")

    built = [("a", PackServices(on_command_service=[broken])), ("b", PackServices(on_command_service=[seen.append]))]

    with caplog.at_level(logging.ERROR):
        hand_over_command_service(built, "service")

    assert seen == ["service"]
    assert "pack 'a' could not take the command service" in caplog.text
