# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The command parameters a command's event names, as the packs declare them.

Every per-target event a command emits carries one summary of the command: its
kind, its targets, and the parameters that say what it asks for. Which
parameters say that is a pack's knowledge (a mode a pack's command sets, say),
so a pack lists them in ``PackRegistration.command_summary_params`` and the
composed app installs them here. The summary names each declared parameter, in
the order the packs declare them, with ``None`` for a command that does not
carry it. The core declares none: its own commands are told apart by kind.

Pure module: no imports beyond the standard library.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["COMMAND_SUMMARY_PARAMS", "CommandSummaryParams"]

#: The summary's own keys, which no pack may declare.
RESERVED_SUMMARY_KEYS = frozenset({"command_kind", "targets"})


class CommandSummaryParams:
    """The parameter names the composed packs put on a command's event, installed once per composed app."""

    def __init__(self) -> None:
        self._names: tuple[str, ...] = ()

    def install(self, names: Iterable[str]) -> None:
        """Make these the declared names, in this order, replacing any installed before.

        Raises ``ValueError`` naming each parameter declared twice or each that
        is one of the summary's own keys, and then leaves the installed names
        as they were.
        """
        seen: list[str] = []
        twice: list[str] = []
        for name in names:
            if name in seen:
                twice.append(name)
            else:
                seen.append(name)
        if twice:
            raise ValueError(f"command summary parameter(s) {sorted(set(twice))} declared more than once")
        if reserved := sorted(set(seen) & RESERVED_SUMMARY_KEYS):
            raise ValueError(f"command summary parameter(s) {reserved} are the summary's own keys")
        self._names = tuple(seen)

    def reset(self) -> None:
        self.install(())

    @property
    def names(self) -> tuple[str, ...]:
        """The declared parameter names, in order."""
        return self._names


#: The parameter names of the product the process composed.
COMMAND_SUMMARY_PARAMS = CommandSummaryParams()
