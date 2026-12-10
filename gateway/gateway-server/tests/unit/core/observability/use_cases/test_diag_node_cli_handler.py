# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the read-only live node-CLI diag handler.

``handle_node_cli`` is the server-side safety choke point: it issues a single
CoAP ``cmd`` RPC for a bare, whitelisted firmware-CLI verb and returns the raw
text — and refuses ANY trailing subcommand so the destructive actions those
verbs carry on the firmware (``sys reboot``, ``events clear``, ``net clear``,
``utc clear``, ``wisun name <x>``, ``wisun disconnect``) can never be smuggled
through. Every rejection must happen BEFORE any CoAP is issued.
"""

from unittest.mock import AsyncMock, Mock

import pytest

from src.core.observability.use_cases.diag_handlers import (
    NODE_CLI_READ_VERBS,
    handle_node_cli,
)

pytestmark = pytest.mark.unit

_MAC = "00:00:5E:EF:10:00:00:04"  # 8-octet EUI-64, the real node address family


def _mesh(response: str = "<<firmware text>>") -> Mock:
    mesh = Mock()
    mesh.send_command = AsyncMock(return_value=response)
    return mesh


class TestBareVerbReads:
    """A bare, whitelisted verb issues exactly one CoAP cmd and returns text."""

    async def test_net_returns_firmware_text(self) -> None:
        mesh = _mesh("advertisements=1234 registrations=5")

        result = await handle_node_cli(mesh, "net", _MAC)

        assert result == {
            "mac": _MAC,
            "verb": "net",
            "response": "advertisements=1234 registrations=5",
        }
        mesh.send_command.assert_awaited_once_with(_MAC, "net")

    @pytest.mark.parametrize("verb", sorted(NODE_CLI_READ_VERBS))
    async def test_every_whitelisted_verb_is_issued_bare(self, verb: str) -> None:
        mesh = _mesh()

        result = await handle_node_cli(mesh, verb, _MAC)

        assert result["response"] == "<<firmware text>>"
        assert result["verb"] == verb
        mesh.send_command.assert_awaited_once_with(_MAC, verb)

    async def test_whitelist_is_exactly_the_six_read_verbs(self) -> None:
        # Pin the allowlist so a future edit that adds a verb carrying a
        # destructive subcommand must consciously update this test.
        assert sorted(NODE_CLI_READ_VERBS) == ["events", "nb", "net", "sys", "utc", "wisun"]

    async def test_name_resolution_uses_store_when_not_a_mac(self) -> None:
        # A non-MAC query resolves to a node address via the store, exactly as
        # handle_twin does, then the RPC targets the resolved MAC.
        store = Mock()
        store.query.return_value = [Mock(device_id=_MAC)]
        mesh = _mesh("ok")

        result = await handle_node_cli(mesh, "sys", "row-7-node", store)

        assert result["mac"] == _MAC
        mesh.send_command.assert_awaited_once_with(_MAC, "sys")


class TestDestructiveSubcommandsRejected:
    """Every destructive subcommand is refused server-side — no CoAP issued."""

    @pytest.mark.parametrize(
        "verb",
        [
            "sys reboot",
            "events clear",
            "net clear",
            "utc clear",
            "wisun disconnect",
            "wisun name evil-net",
        ],
    )
    async def test_subcommand_is_refused_without_issuing_coap(self, verb: str) -> None:
        mesh = _mesh()

        result = await handle_node_cli(mesh, verb, _MAC)

        assert "error" in result
        assert result["allowed"] == sorted(NODE_CLI_READ_VERBS)
        mesh.send_command.assert_not_called()

    async def test_trailing_whitespace_alone_is_refused(self) -> None:
        # Even a bare verb with stray whitespace is refused: the bare-token
        # contract is strict so nothing past the verb can ride along.
        mesh = _mesh()

        result = await handle_node_cli(mesh, "net ", _MAC)

        assert "error" in result
        mesh.send_command.assert_not_called()


class TestUnknownAndEmptyVerbsRejected:
    """Unknown / empty verbs are refused — no CoAP issued."""

    @pytest.mark.parametrize("verb", ["reboot", "foo", "version", "help", ""])
    async def test_non_whitelisted_verb_is_refused(self, verb: str) -> None:
        mesh = _mesh()

        result = await handle_node_cli(mesh, verb, _MAC)

        assert "error" in result
        mesh.send_command.assert_not_called()


class TestTransportAndGuardErrors:
    """Transport failures become structured error dicts; None mesh is guarded."""

    async def test_mesh_service_none_returns_error(self) -> None:
        result = await handle_node_cli(None, "net", _MAC)

        assert result == {"error": "MeshService not initialized"}

    async def test_offline_node_error_is_translated_not_raised(self) -> None:
        from src.core.devices.exceptions.mesh_exceptions import MeshNodeOfflineError

        mesh = Mock()
        mesh.send_command = AsyncMock(side_effect=MeshNodeOfflineError(_MAC))

        result = await handle_node_cli(mesh, "wisun", _MAC)

        assert result["mac"] == _MAC
        assert result["verb"] == "wisun"
        assert "MeshNodeOfflineError" in result["error"]
