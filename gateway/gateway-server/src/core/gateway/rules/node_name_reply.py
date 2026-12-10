# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tell a node its network name, and read what it says back.

Pure rule. Nodes never learn the Wi-SUN network name from the gateway, so a
rename sends each one ``wisun name <new>`` on its command line. The main SoC's firmware
(``cmd_wisun`` in ports/wisun/node/net_wisun_mesh.c, its replies word for word) sets the name in memory and
in its saved copy at once, then replies::

    Network name set to "<name>" (saved to NVM3, reboot to apply)\\r\\n

where ``<name>`` is what it now holds, read back from memory. So the reply is
the read-back: a node is confirmed when it parses and names exactly the new
name. It proves the name in memory, not the saved copy; no command reads that,
and a failed save is only logged on the node. The "reboot to apply" is the
firmware's wording and is wrong: the node uses the new name at its next join.

Firmware splits the command line on whitespace and cuts a name to 32
characters without an error, so only a name that passes the network name rule
(letters, digits, ``.``, ``_``, ``-``; 1 to 32) arrives intact.

A secure firmware build runs ``wisun name <new>`` over USB only: over the mesh
it replies with the one refusal of ``shared/mesh_commands.py`` and changes
nothing. It does answer the bare read ``wisun name``::

    Network Name: <name>\r\n

so a node already renamed over USB can still be told apart from one that needs
it.
"""

from __future__ import annotations

from typing import Optional

from src.mesh.mesh_commands import REFUSAL

#: The reply to ``wisun name <new>`` around the name, without its line end.
NAME_SET_REPLY_PREFIX = 'Network name set to "'
NAME_SET_REPLY_SUFFIX = '" (saved to NVM3, reboot to apply)'


#: The reply to a bare ``wisun name`` before the name, without its line end.
NAME_GET_REPLY_PREFIX = "Network Name: "

#: The line that reads a node's network name.
GET_NAME_COMMAND = "wisun name"


def set_name_command(name: str) -> str:
    """The command line that tells a node to use ``name``."""
    return f"wisun name {name}"


def name_in_set_reply(reply: str) -> Optional[str]:
    """The name a node says it set, or None when ``reply`` is not the firmware's set reply."""
    text = reply.removesuffix("\n").removesuffix("\r")
    if not (text.startswith(NAME_SET_REPLY_PREFIX) and text.endswith(NAME_SET_REPLY_SUFFIX)):
        return None
    if len(text) < len(NAME_SET_REPLY_PREFIX) + len(NAME_SET_REPLY_SUFFIX):
        return None
    return text[len(NAME_SET_REPLY_PREFIX) : len(text) - len(NAME_SET_REPLY_SUFFIX)]


def name_in_get_reply(reply: str) -> Optional[str]:
    """The name a node says it holds, or None when ``reply`` is not the firmware's read reply."""
    text = reply.strip()
    if not text.startswith(NAME_GET_REPLY_PREFIX):
        return None
    return text[len(NAME_GET_REPLY_PREFIX) :] or None


def is_refusal(reply: str) -> bool:
    """Whether ``reply`` is a secure build refusing a line it runs over USB only."""
    return reply.strip() == REFUSAL
