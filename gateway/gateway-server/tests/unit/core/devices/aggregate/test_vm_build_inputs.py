# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for VMBuildInputs value object."""

from __future__ import annotations

import dataclasses

import pytest

from src.core.devices.aggregate.vm_build_inputs import VMBuildInputs
from src.core.devices.enums import NodeStatusEnum

pytestmark = pytest.mark.unit


class TestVMBuildInputs:
    def test_constructs_with_defaults(self) -> None:
        inputs = VMBuildInputs()
        assert inputs.name is None
        assert inputs.node_id is None
        assert inputs.active_alarm_count == 0
        assert inputs.node_status is NodeStatusEnum.NORMAL

    def test_is_frozen(self) -> None:
        inputs = VMBuildInputs(name="N-17")
        with pytest.raises(dataclasses.FrozenInstanceError):
            inputs.name = "N-18"  # type: ignore[misc]

    def test_equality_by_field_values(self) -> None:
        a = VMBuildInputs(name="N-17", active_alarm_count=2)
        b = VMBuildInputs(name="N-17", active_alarm_count=2)
        c = VMBuildInputs(name="N-17", active_alarm_count=3)
        assert a == b
        assert a != c
