# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's wall-clock response fields (``PackRegistration.wall_clock_fields``).

The golden master's normalizer masks each as a wall timestamp, so a recorded
answer replays the same whenever it is captured. These tests compose a pack
made up here, never a product's.
"""

from __future__ import annotations

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.shared.wall_clock_fields import WALL_CLOCK_FIELDS
from tests.golden._normalize import TS_SENTINEL, GoldenNormalizer, is_wall_timestamp_key

pytestmark = pytest.mark.unit

_PACK = PackRegistration(id="windows", wall_clock_fields=frozenset({"windowOpened"}))


def test_composing_a_pack_installs_its_wall_clock_fields() -> None:
    reset_to([_PACK])
    assert WALL_CLOCK_FIELDS.names() == {"windowOpened"}
    reset_to([])
    assert WALL_CLOCK_FIELDS.names() == frozenset()


def test_the_normalizer_masks_a_packs_wall_clock_field_wherever_it_appears() -> None:
    reset_to([_PACK])
    answer = {"summary": {"windowOpened": "2026-01-02T03:04:05Z", "windowShut": "2026-01-02T04:04:05Z"}}

    assert GoldenNormalizer().normalize(answer) == {
        "summary": {"windowOpened": TS_SENTINEL, "windowShut": "2026-01-02T04:04:05Z"}
    }


def test_a_field_no_composed_pack_names_is_left_alone() -> None:
    reset_to([])
    assert not is_wall_timestamp_key("windowOpened")
