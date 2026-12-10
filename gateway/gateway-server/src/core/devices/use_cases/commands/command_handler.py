# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CommandHandler protocol — the interface each engine implements to plug
into CommandService.

Each engine (BulkJob, Rollout, Commissioning, and the ones packs register)
has a thin Handler wrapper class that implements this protocol. Engine
internals are unchanged; the Handler translates Command parameters to the
engine's existing signature.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from uuid import UUID

    from src.core.devices.use_cases.commands.command import Command
    from src.core.devices.use_cases.commands.command_handle import CommandHandle


@runtime_checkable
class CommandHandler(Protocol):
    #: Whether a command of this handler's kind may name no targets: it acts
    #: on the whole fleet (one ``fleet`` event, an effect broadcast at the mesh
    #: layer), or runs with nobody to send to. False requires a non-empty
    #: ``target_set``. A handler that does not inherit this protocol declares
    #: it, since a structural match needs every member.
    fleet_scoped: bool = False

    def execute(self, command: Command) -> CommandHandle:
        """Dispatch to the engine and return an initial handle.
        Long-running work continues in the engine's own tick loop;
        status transitions are reported via the injected CommandStatusPort.
        """
        ...

    def cancel(self, command_id: UUID, *, actor: str | None = None) -> bool:
        """Cancel the command if possible. Returns True if cancellation
        was applied; False if already terminal or handler cannot cancel.
        ``actor`` names the operator requesting the cancel; handlers
        that don't attribute cancellations ignore it.
        """
        ...
