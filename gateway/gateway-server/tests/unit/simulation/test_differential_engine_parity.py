# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Parity: the mock differential engine's deadband thresholds and float
comparator match the firmware constants and ``float_changed_with_threshold``.

The mock (base_node.py) reproduces the firmware's deadband-based differential
reporting in Python. If the firmware constants in features.h drift (e.g. someone
changes FLOAT_DEADBAND_DEFAULT) without updating the mock, the e2e/integration
tiers would silently encode a wrong assumption. This locks the two together.

Firmware source of truth:
  the generated features.h (shared/feature_encoder.py writes the constants)
    FLOAT_DEADBAND_DEFAULT 0.1f
    FLOAT_DEADBAND_TEMP    1.0f
  firmware/core/data_model.c float_changed_with_threshold():
    NaN == NaN -> no change; NaN ^ value -> change; abs(new-old) > threshold.
"""

import math

from src.mesh.feature_encoder import ChangeDetect
from src.simulation.mock.core.base_node import _DEADBAND_THRESHOLDS, _float_changed

# Firmware constants (features.h:98-99), restated here as the contract anchor.
FW_FLOAT_DEADBAND_DEFAULT = 0.1
FW_FLOAT_DEADBAND_TEMP = 1.0


def test_deadband_thresholds_match_firmware_constants() -> None:
    assert _DEADBAND_THRESHOLDS[ChangeDetect.EXACT] == 0.0
    assert _DEADBAND_THRESHOLDS[ChangeDetect.DEADBAND_DEFAULT] == FW_FLOAT_DEADBAND_DEFAULT
    assert _DEADBAND_THRESHOLDS[ChangeDetect.DEADBAND_1_0] == FW_FLOAT_DEADBAND_TEMP


def test_deadband_map_covers_every_change_detect_mode() -> None:
    # Every ChangeDetect enum member must have a threshold, or the engine would
    # fall back to 0.0 silently for a new mode.
    for mode in ChangeDetect:
        assert mode in _DEADBAND_THRESHOLDS, f"missing threshold for {mode!r}"


def test_float_changed_strictly_greater_than_threshold() -> None:
    # Firmware uses ``> threshold`` (strict): exactly at the threshold is NOT a change.
    threshold = FW_FLOAT_DEADBAND_DEFAULT
    assert _float_changed(0.0, 0.2, threshold) is True  # 0.2 > 0.1 -> change
    assert _float_changed(0.0, 0.05, threshold) is False  # 0.05 < 0.1 -> no change
    assert _float_changed(0.0, 0.1, threshold) is False  # exactly 0.1 -> NOT > 0.1
    assert _float_changed(0.0, 0.1000001, threshold) is True  # just over -> change


def test_float_changed_is_symmetric_in_direction() -> None:
    threshold = FW_FLOAT_DEADBAND_DEFAULT
    assert _float_changed(5.0, 5.2, threshold) is True
    assert _float_changed(5.2, 5.0, threshold) is True
    assert _float_changed(5.0, 5.05, threshold) is False


def test_float_changed_nan_semantics_match_firmware() -> None:
    threshold = FW_FLOAT_DEADBAND_DEFAULT
    nan = math.nan
    assert _float_changed(nan, nan, threshold) is False  # NaN == NaN -> no change
    assert _float_changed(nan, 1.0, threshold) is True  # NaN -> value -> change
    assert _float_changed(1.0, nan, threshold) is True  # value -> NaN -> change
