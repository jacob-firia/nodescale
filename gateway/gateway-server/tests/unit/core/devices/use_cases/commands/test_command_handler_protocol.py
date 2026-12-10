# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

from src.core.devices.use_cases.commands.command_handler import CommandHandler


def test_command_handler_is_runtime_checkable():
    class GoodHandler:
        fleet_scoped = False

        def execute(self, command):
            return None

        def cancel(self, command_id):
            return True

    assert isinstance(GoodHandler(), CommandHandler)


def test_class_missing_execute_does_not_satisfy_protocol():
    class BadHandler:
        def cancel(self, command_id):
            return True

    assert not isinstance(BadHandler(), CommandHandler)


def test_class_missing_cancel_does_not_satisfy_protocol():
    class BadHandler:
        def execute(self, command):
            return None

    assert not isinstance(BadHandler(), CommandHandler)


def test_a_handler_that_inherits_the_protocol_is_not_fleet_scoped():
    class Inheriting(CommandHandler):
        def execute(self, command):
            return None

        def cancel(self, command_id, *, actor=None):
            return True

    assert isinstance(Inheriting(), CommandHandler)
    assert Inheriting().fleet_scoped is False
