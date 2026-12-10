# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Fake of ``nodescale.cli``: commands on the node's console. ``Node.cli(line)`` runs one."""

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None

_MAX_COMMANDS = 8


def register(name, handler, help="", /):  # noqa: A002
    if not callable(handler):
        raise TypeError("the handler must be callable")
    if not isinstance(name, str) or not 1 <= len(name) <= 15 or " " in name:
        raise ValueError("a command's name is 1 to 15 characters")
    if name in _node.commands or name in _node.core_commands:
        raise ValueError("%s is taken" % name)
    if len(_node.commands) >= _MAX_COMMANDS:
        raise ValueError("8 commands are already registered")
    _node.commands[name] = (handler, str(help)[:47])


def run(line, /):
    if not line.strip():
        raise ValueError("an empty line")
    name = line.split(None, 1)[0]
    if name in _node.commands:
        raise ValueError("%s is a Python command: call it directly" % name)
    reply = _node.core_commands.get(name)
    if reply is None:
        raise ValueError("unknown command %s" % name)
    return reply(line) if callable(reply) else reply
