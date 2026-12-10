# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Domain exceptions for CommandService validation failures."""

from __future__ import annotations


class CommandError(Exception):
    """Base for command-system domain errors."""


class CommandKindUnsupportedError(CommandError):
    """No CommandHandler is registered for the given Command.kind."""


class DuplicateCommandError(CommandError):
    """A Command with the same command_id is already in the ring."""


class EmptyTargetSetError(CommandError):
    """Command.target_set is empty for a Command kind that requires targets."""


class InvalidSourceError(CommandError):
    """SourceKind / SourceSubsystem combination violates the taxonomy."""


class CommandNotFoundError(CommandError):
    """Command was not in the ring (or has rolled past)."""
