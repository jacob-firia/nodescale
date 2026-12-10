# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's device kind is built by the pack's builder, before the generic fallback."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import pytest

from src.core.devices.node_domain import Node
from src.core.devices.rules import build_node_view_model as builder_module
from src.core.devices.rules.build_node_view_model import build_node_view_model
from src.core.devices.rules.node_view_model_base import NodeViewModelBase
from src.core.devices.rules.pack_view_builders import CORE_BUILT_KINDS, PACK_VIEW_BUILDERS, PackViewInputs

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 13, tzinfo=UTC)


class _GizmoViewModel(NodeViewModelBase):
    kind: Literal["gizmo"] = "gizmo"
    spin: int = 0


class _KindNode(Node):
    """A node whose role is given, as a pack's classification would give it."""

    __slots__ = ("_kind",)

    def __init__(self, kind: str) -> None:
        super().__init__("AA:BB:CC:DD:EE:01")
        self._kind = kind

    @property
    def device_type(self) -> str | None:
        return self._kind


def _node(kind: str) -> Node:
    node = _KindNode(kind)
    node.merge_feature_data("gizmo", {"spin": 7})
    return node


def test_a_pack_kind_is_built_by_its_pack() -> None:
    seen: list[tuple[dict[str, Any], PackViewInputs]] = []

    def build(node: Any, base: dict[str, Any], inputs: PackViewInputs) -> _GizmoViewModel:
        seen.append((base, inputs))
        return _GizmoViewModel(**base, spin=node.get_feature_data("gizmo")["spin"])

    PACK_VIEW_BUILDERS.install([("gizmo", build)])
    vm = build_node_view_model(node=_node("gizmo"), now=NOW, node_id="N-1", name="Gizmo 1")

    assert isinstance(vm, _GizmoViewModel)
    assert (vm.kind, vm.spin, vm.name) == ("gizmo", 7, "Gizmo 1")
    assert (seen[0][0]["id"], vm.id) == ("N-1", "N-1")


def test_a_pack_builder_gets_what_the_caller_had_beyond_the_node() -> None:
    seen: list[PackViewInputs] = []

    def build(_node: Any, base: dict[str, Any], inputs: PackViewInputs) -> _GizmoViewModel:
        seen.append(inputs)
        return _GizmoViewModel(**base)

    PACK_VIEW_BUILDERS.install([("gizmo", build)])
    context: dict[str, Any] = {"site": "north"}
    build_node_view_model(node=_node("gizmo"), now=NOW, node_id="N-1", sync_states={}, fleet_ctx=context)  # type: ignore[arg-type]

    assert seen == [PackViewInputs(now=NOW, sync_states={}, context=context)]


def test_a_kind_the_product_does_not_serve_stays_generic() -> None:
    PACK_VIEW_BUILDERS.install([("gizmo", lambda _n, base, _inputs: _GizmoViewModel(**base))])
    vm = build_node_view_model(
        node=_node("gizmo"), now=NOW, node_id="N-1", served_kinds=frozenset({"unknown"})
    )
    assert vm.kind == "unknown"


def test_with_no_builder_a_pack_kind_is_generic() -> None:
    vm = build_node_view_model(node=_node("gizmo"), now=NOW, node_id="N-1")
    assert vm.kind == "unknown"


def test_the_builder_names_only_the_core_kinds() -> None:
    # A new device kind comes through a pack's builder, never as another branch here.
    tree = ast.parse(Path(builder_module.__file__).read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "build_node_view_model")
    compared = {
        c.value
        for node in ast.walk(fn)
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "kind"
        for c in node.comparators
        if isinstance(c, ast.Constant) and isinstance(c.value, str)
    }
    assert compared <= CORE_BUILT_KINDS
