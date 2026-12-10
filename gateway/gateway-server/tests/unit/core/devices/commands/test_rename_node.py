# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A rename that changes the name leaves an audit row naming who made it.

An agent and a person both rename nodes through the same route, and a name an
agent chose has to be traceable to that agent: the row carries the actor (an
agent session's actor is ``agent:<label>``) and the sign-in it came through.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.exceptions.node_already_exists import NodeAlreadyExistsError
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.rename_node import rename_node_command
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit

_NODE = "node-1"


def _store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.put(
        NodeConfig,
        _NODE,
        NodeConfig(node_id=_NODE, device_id="AA:BB:CC:DD:EE:FF", name="Node 1"),
        source="test_setup",
    )
    return store


def _service(*, duplicate: bool = False) -> Any:
    service = MagicMock()
    service.check_duplicate_name.return_value = duplicate
    return service


def test_a_rename_writes_one_audit_row_naming_the_actor_and_sign_in() -> None:
    audit = MagicMock()
    result = rename_node_command(
        _NODE,
        "Cold room east",
        _service(),
        _store(),
        actor="agent:site-helper",
        auth_source="agent",
        audit_log=audit,
    )

    assert result.new_name == "Cold room east"
    audit.write.assert_called_once_with(
        action="rename_node",
        target=_NODE,
        user="agent:site-helper",
        details={"old_name": "Node 1", "new_name": "Cold room east", "auth_source": "agent"},
    )


def test_an_unchanged_name_writes_no_row() -> None:
    audit = MagicMock()
    rename_node_command(_NODE, "Node 1", _service(), _store(), actor="a", audit_log=audit)
    audit.write.assert_not_called()


def test_a_refused_rename_writes_no_row() -> None:
    audit = MagicMock()
    with pytest.raises(NodeAlreadyExistsError):
        rename_node_command(_NODE, "Taken", _service(duplicate=True), _store(), actor="a", audit_log=audit)
    audit.write.assert_not_called()
