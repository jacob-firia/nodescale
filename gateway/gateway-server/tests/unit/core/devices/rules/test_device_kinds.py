# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The device-kind table: the core names none, and a pack declares its own."""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import (
    CORE_DEVICE_KINDS,
    DeviceKind,
    agent_may_put_in_service,
    device_kinds,
    register_device_kinds,
    role_for_kind,
    takes_service_state,
)

#: A kind a pack registered before each test.
SOIL_PROBE = DeviceKind("soil_probe", "soil", 40, in_service_moves_hardware=False)


@pytest.fixture
def fresh_table(monkeypatch: pytest.MonkeyPatch):
    """A table holding the core's kinds and SOIL_PROBE, not yet read; restored afterwards."""
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, SOIL_PROBE)})
    monkeypatch.setattr(dc, "_device_kinds_read", False)
    dc.classification_kind_discriminators.cache_clear()
    dc.device_kind_discriminators.cache_clear()
    yield
    dc.classification_kind_discriminators.cache_clear()
    dc.device_kind_discriminators.cache_clear()


@pytest.mark.unit
@pytest.mark.usefixtures("fresh_table")
class TestDeviceKinds:
    def test_the_core_names_no_kind(self) -> None:
        assert CORE_DEVICE_KINDS == ()
        assert [k.kind for k in device_kinds()] == ["soil_probe"]

    def test_a_kind_may_be_declared_again_as_it_is_registered(self) -> None:
        register_device_kinds([replace(SOIL_PROBE)])
        assert device_kinds() == (SOIL_PROBE,)

    def test_a_new_kind_joins_in_priority_order(self) -> None:
        register_device_kinds([DeviceKind("river_buoy", "buoy", 35), DeviceKind("tide_gauge", "tide", 50)])
        assert [k.kind for k in device_kinds()] == ["river_buoy", "soil_probe", "tide_gauge"]
        assert role_for_kind("river_buoy") == "buoy"

    def test_a_registered_kind_declared_differently_is_refused(self) -> None:
        with pytest.raises(ValueError, match="'soil_probe' is declared as"):
            register_device_kinds([DeviceKind("soil_probe", "soil", 45)])

    def test_a_priority_another_kind_holds_is_refused(self) -> None:
        with pytest.raises(ValueError, match="priority 40, held by 'soil_probe'"):
            register_device_kinds([DeviceKind("river_buoy", "buoy", 40)])

    def test_a_new_kind_after_the_table_was_read_is_refused(self) -> None:
        dc.classification_kind_discriminators()
        with pytest.raises(RuntimeError, match="registered after the device kinds were read"):
            register_device_kinds([DeviceKind("river_buoy", "buoy", 35)])
        # Re-declaring a known kind stays harmless once read.
        register_device_kinds([replace(SOIL_PROBE)])

    def test_an_unregistered_kind_has_no_role(self) -> None:
        assert role_for_kind("unknown") is None


@pytest.mark.unit
@pytest.mark.usefixtures("fresh_table")
def test_a_kind_declares_whether_it_takes_a_service_state() -> None:
    register_device_kinds(
        [DeviceKind("river_buoy", "buoy", 35, in_service_toggle=False), DeviceKind("tide_gauge", "tide", 50)]
    )
    assert takes_service_state("tide_gauge")
    assert takes_service_state("soil_probe")
    assert not takes_service_state("river_buoy")


@pytest.mark.unit
@pytest.mark.usefixtures("fresh_table")
def test_a_node_not_yet_classified_takes_a_service_state() -> None:
    # Refusing it would block taking a node out of service before its first poll.
    assert takes_service_state(None)
    assert takes_service_state("unknown")
    assert takes_service_state("a_kind_nobody_declared")


@pytest.mark.unit
@pytest.mark.usefixtures("fresh_table")
def test_an_agent_may_put_in_service_only_a_kind_declared_to_move_no_hardware() -> None:
    register_device_kinds(
        [
            DeviceKind("river_buoy", "buoy", 35),  # leaves it unset
            DeviceKind("tide_gauge", "tide", 50, in_service_moves_hardware=True),
            DeviceKind("rain_gauge", "rain", 60, in_service_toggle=False, in_service_moves_hardware=False),
        ]
    )
    assert agent_may_put_in_service("soil_probe")
    assert not agent_may_put_in_service("tide_gauge")
    assert not agent_may_put_in_service("river_buoy")
    assert not agent_may_put_in_service("rain_gauge")
    assert not agent_may_put_in_service(None)
    assert not agent_may_put_in_service("unknown")
