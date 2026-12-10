# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The name a person's agent host keeps this gateway under, served with each new agent key."""

from __future__ import annotations

import re

#: The longest name this gateway serves. Claude Code calls each tool
#: ``mcp__<server>__<tool>`` and refuses a tool name over 64 characters; 32 for
#: the server leaves 27 for the longest tool name the agent may ever register.
MAX_SERVER_NAME = 32

_WORD = re.compile(r"[a-z0-9]+")


def agent_server_name(label: str, prefix: str) -> str:
    """``<prefix>-<slug>``: the name the pasted line adds this gateway under, at most 32 characters.

    ``label`` is what the gateway calls itself in its refusals (the site name an
    owner gave, else the machine's host name), so the server a person sees in
    their agent and the gateway a refusal names are the same place. The slug is
    the label's runs of lower-case ASCII letters and digits, joined by ``-``;
    it is cut so the whole name fits in ``MAX_SERVER_NAME`` and loses a dash it
    would end on. A label with no letter or digit gives the prefix alone.
    ``prefix`` is the ``AGENT_SERVER_PREFIX`` setting, which the settings check
    holds to 1 to 16 characters starting with a letter, so every name is safe to
    put in a shell line unquoted.
    """
    slug = "-".join(_WORD.findall(label.lower()))
    slug = slug[: MAX_SERVER_NAME - len(prefix) - 1].rstrip("-")
    return f"{prefix}-{slug}" if slug else prefix
