# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""_canonicalize_float32 unit tests.

The codec's float32 canonicalization is the unified site for both:
- Quantizing float64 widened from float32 wire data back to a clean
  shortest decimal.
- Scrubbing NaN/Inf that arises from firmware init_value=NaN for
  a sensor that has not read yet.
"""

import math

import pytest

from src.mesh.codec import _canonicalize_float32

pytestmark = pytest.mark.unit


def test_finite_float_canonicalizes() -> None:
    # float32-widened-to-float64 noise gets cropped at digit 7
    assert _canonicalize_float32(22.5) == 22.5
    assert _canonicalize_float32(0.1) == 0.1
    assert _canonicalize_float32(60.0) == 60.0


def test_nan_returns_none() -> None:
    assert _canonicalize_float32(float("nan")) is None


def test_positive_inf_returns_none() -> None:
    assert _canonicalize_float32(float("inf")) is None


def test_negative_inf_returns_none() -> None:
    assert _canonicalize_float32(float("-inf")) is None


def test_negative_zero_preserved() -> None:
    """Sign-of-zero edge: -0.0 must round-trip as -0.0, not 0.0."""
    result = _canonicalize_float32(-0.0)
    assert result is not None  # narrow Optional for type-checker
    assert result == 0.0  # value-equal
    assert math.copysign(1.0, result) == -1.0  # sign preserved


def test_none_passes_through() -> None:
    assert _canonicalize_float32(None) is None


def test_zero_passes_through() -> None:
    assert _canonicalize_float32(0.0) == 0.0


def test_negative_finite_canonicalizes() -> None:
    assert _canonicalize_float32(-46.5) == -46.5
