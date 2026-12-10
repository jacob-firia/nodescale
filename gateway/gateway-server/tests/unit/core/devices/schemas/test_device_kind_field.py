# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the additive registry-owned ``kind`` field.

``kind`` is the open-string successor to the deprecated ``device_type`` label
and per-kind capability booleans. On the two battery schemas it mirrors the
already-classified ``device_type``; on the node schemas it is resolved from
the open ``roles`` map by the priority each registered kind declares. Both
derivations must agree with the kind a legacy consumer would have picked —
that equivalence is what lets a consumer switch to ``kind``.
"""

from __future__ import annotations

import pytest

from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import (
    CORE_DEVICE_KINDS,
    DeviceKind,
    kind_from_roles,
    register_device_kinds,
)
from src.core.devices.schemas.base import NodeLiveStatus, NodeLocation
from src.core.devices.schemas.node import NodeDetail, NodeSummaryFlat

pytestmark = pytest.mark.unit


@pytest.fixture
def probe_kinds(monkeypatch: pytest.MonkeyPatch):
    """Three kinds packs might declare, the environmental sensor's between the other two."""
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in CORE_DEVICE_KINDS})
    monkeypatch.setattr(dc, "_device_kinds_read", False)
    register_device_kinds(
        [
            DeviceKind("river_buoy", "buoy", 10),
            DeviceKind("env_sensor", "envsensor", 40),
            DeviceKind("tide_gauge", "tide", 50),
        ]
    )
    yield
    dc.classification_kind_discriminators.cache_clear()
    dc.device_kind_discriminators.cache_clear()


# ---------------------------------------------------------------------------
# kind_from_roles — the shared priority resolver
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("probe_kinds")
@pytest.mark.parametrize(
    ("roles", "expected"),
    [
        ({"buoy": True}, "river_buoy"),
        ({"envsensor": True}, "env_sensor"),
        ({"tide": True}, "tide_gauge"),
        ({}, "unknown"),
        # Hybrid → the lowest priority wins.
        ({"buoy": True, "envsensor": True, "tide": True}, "river_buoy"),
        ({"envsensor": True, "tide": True}, "env_sensor"),
        # A role no kind names is a composition and never decides the kind.
        ({"tide": True, "tide_logger": True}, "tide_gauge"),
        ({"tide_logger": True}, "unknown"),
    ],
)
def test_kind_from_roles_priority(roles: dict[str, bool], expected: str) -> None:
    assert kind_from_roles(roles) == expected


# ---------------------------------------------------------------------------
# Node schemas — kind resolved from the open roles map
# ---------------------------------------------------------------------------


def _summary(**fields: object) -> NodeSummaryFlat:
    return NodeSummaryFlat(
        id="N-1",
        name="N-1",
        mac_address="AA:BB:CC:DD:EE:FF",
        online=True,
        node_status="normal",
        **fields,
    )


@pytest.mark.usefixtures("probe_kinds")
@pytest.mark.parametrize(
    ("roles", "expected"),
    [
        ({"buoy": True}, "river_buoy"),
        ({"envsensor": True}, "env_sensor"),
        ({}, "unknown"),
    ],
)
def test_node_summary_kind_from_roles(roles: dict[str, bool], expected: str) -> None:
    summary = _summary(roles=roles)
    assert summary.kind == expected
    assert summary.model_dump(by_alias=True)["kind"] == expected


def test_node_summary_roles_serialize_open() -> None:
    """`roles` reaches the wire as an open map, so a role the core schema never
    names round-trips unchanged — the property the whole field exists for."""
    summary = _summary(roles={"envsensor": True, "somepack.future": True})
    dumped = summary.model_dump(by_alias=True)["roles"]
    assert dumped == {"envsensor": True, "somepack.future": True}
    assert summary.kind == "env_sensor"


def test_node_detail_inherits_computed_kind() -> None:
    detail = NodeDetail(
        id="N-2",
        name="N-2",
        mac_address="11:22:33:44:55:66",
        location=NodeLocation(),
        status=NodeLiveStatus(online=True),
        temperature_sensors=[],
        node_status="normal",
        roles={"envsensor": True},
    )
    assert detail.kind == "env_sensor"
    assert detail.model_dump(by_alias=True)["kind"] == "env_sensor"
