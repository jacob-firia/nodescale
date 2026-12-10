# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture guard: MeshServicePort.get_node return type must be narrow
enough that application-layer code cannot accidentally call domain aggregate
methods on the result."""

from typing import get_type_hints

from src.core.devices.ports import MeshServicePort


def test_get_node_returns_transport_node_view() -> None:
    """The return type annotation is TransportNodeView | None, not Any | None."""
    hints = get_type_hints(MeshServicePort.get_node)
    return_hint = hints["return"]
    assert "TransportNodeView" in repr(
        return_hint
    ), f"MeshServicePort.get_node should return TransportNodeView | None, got: {return_hint!r}"


def test_transport_node_view_protocol_omits_aggregate_methods() -> None:
    """TransportNodeView Protocol must not declare get_feature_set or
    get_feature_data — those belong on the domain Node aggregate."""
    from src.core.devices.ports import TransportNodeView

    members = dir(TransportNodeView)
    assert "get_feature_set" not in members, (
        "TransportNodeView must not expose get_feature_set — that's a domain "
        "aggregate method and exposing it on the transport Protocol re-enables "
        "the class of bug this invariant guards against."
    )
    assert "get_feature_data" not in members, "TransportNodeView must not expose get_feature_data — same reason."
