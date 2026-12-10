# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The name an agent's host keeps this gateway under: ``<prefix>-<slug of the site>``, at most 32 characters.

Claude Code names each tool ``mcp__<server>__<tool>`` and refuses a name over
64 characters, so the cap on the server's name is what keeps every tool the
agent registers usable; the last test reads those tools from the agent package
itself.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.auth.agent_server_name import MAX_SERVER_NAME, agent_server_name

pytestmark = pytest.mark.unit

AGENT_SRC = Path(__file__).resolve().parents[4].parent / "packages" / "core" / "agent" / "src"


def test_the_name_is_the_prefix_and_the_site_names_letters_and_digits() -> None:
    assert agent_server_name("Cold Storage North", "nodescale") == "nodescale-cold-storage-north"
    assert agent_server_name("North Warehouse #2", "orchard") == "orchard-north-warehouse-2"


def test_a_host_name_gives_the_same_shape() -> None:
    assert agent_server_name("Alices-MBP.home.local", "nodescale") == "nodescale-alices-mbp-home-local"
    assert agent_server_name("gw_01..LAB", "nodescale") == "nodescale-gw-01-lab"


def test_a_200_character_site_name_is_cut_to_32_with_no_trailing_dash() -> None:
    site = ("North Warehouse " * 13)[:200]
    assert len(site) == 200
    name = agent_server_name(site, "nodescale")
    # "nodescale-" leaves 22 characters; the 22nd is the dash after the second "north".
    assert name == "nodescale-north-warehouse-north"
    assert len(name) <= MAX_SERVER_NAME == 32


@pytest.mark.parametrize("site", ["x" * 200, "Ab-" * 70, "1 2 3 4 5 6 7 8 9 " * 12])
def test_every_long_name_fits_and_ends_in_a_letter_or_digit(site: str) -> None:
    name = agent_server_name(site, "nodescale")
    assert len(name) <= 32
    assert re.fullmatch(r"nodescale-[a-z0-9]+(-[a-z0-9]+)*", name), name


def test_the_longest_prefix_still_leaves_room_for_the_site() -> None:
    prefix = "abcdefghijklmnop"  # 16, the most the setting allows
    name = agent_server_name("Cold Storage North Distribution", prefix)
    assert name == "abcdefghijklmnop-cold-storage-no"
    assert len(name) == 32


@pytest.mark.parametrize("site", ["", "   ", "☀ — !!", "日本語", "---"])
def test_a_name_with_no_letter_or_digit_gives_the_prefix_alone(site: str) -> None:
    assert agent_server_name(site, "nodescale") == "nodescale"


def _registered_tools() -> list[str]:
    """The tools the agent's server registers on a gateway: ``VERBS`` in its ``server.ts``, by each verb's ``name``.

    A gateway's agent host registers the verbs and no host tools of its own, so
    these are every tool a person's Claude Code sees under the gateway's name.
    """
    server = (AGENT_SRC / "server.ts").read_text(encoding="utf-8")
    block = re.search(r"export const VERBS = \[(.*?)\] as const", server, re.DOTALL)
    assert block, "server.ts no longer declares `export const VERBS = [...] as const`"
    names = []
    for ident in re.findall(r"\b(\w+)\b", block.group(1)):
        module = re.search(rf"import \{{ {ident} \}} from '\./(verbs/[\w-]+)\.js'", server)
        assert module, f"cannot find where server.ts imports the verb {ident}"
        source = (AGENT_SRC / f"{module.group(1)}.ts").read_text(encoding="utf-8")
        name = re.search(rf"export const {ident} = defineVerb\(\{{\s*name: '([^']+)'", source)
        assert name, f"cannot read the name of the verb {ident} in {module.group(1)}.ts"
        names.append(name.group(1))
    return names


def test_every_tool_the_agent_registers_fits_claude_codes_64_character_tool_name() -> None:
    tools = _registered_tools()
    assert len(tools) >= 8, tools
    longest = agent_server_name("x" * 200, "abcdefghijklmnop")
    assert len(longest) == MAX_SERVER_NAME
    for tool in tools:
        assert len(f"mcp__{longest}__{tool}") <= 64, tool
