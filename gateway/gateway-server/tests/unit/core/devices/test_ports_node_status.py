# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Smoke tests for domain port type aliases."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from src.core.devices.ports import NodeStatusChangeObserver

pytestmark = pytest.mark.unit


def test_node_status_change_observer_is_importable() -> None:
    """The NodeStatusChangeObserver type alias must be importable from domain.devices.ports."""
    from src.core.devices.ports import NodeStatusChangeObserver

    assert NodeStatusChangeObserver is not None


def test_node_status_change_observer_accepts_mac_old_new_callable() -> None:
    """A plain function matching (mac, old, new) -> None satisfies the alias at runtime.

    Type aliases are structural in Python, so the best we can do at runtime is
    verify that a concrete callable matching the expected shape can be assigned
    to a variable annotated with the alias without raising.
    """
    from src.mesh.feature_data import ConnectionStatus

    def observer(mac: str, old: ConnectionStatus, new: ConnectionStatus) -> None:
        _ = (mac, old, new)

    # Assigning to a variable annotated with the alias must not raise.
    registered: NodeStatusChangeObserver = observer
    registered("AA:BB:CC:DD:EE:01", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)
