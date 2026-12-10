# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Severity enum."""

from __future__ import annotations

import pytest

from src.core.observability.severity import Severity

pytestmark = pytest.mark.unit


def test_severity_ordering_low_to_critical():
    assert Severity.LOW < Severity.MEDIUM < Severity.HIGH < Severity.CRITICAL


def test_severity_int_values_are_stable():
    assert int(Severity.LOW) == 1
    assert int(Severity.MEDIUM) == 2
    assert int(Severity.HIGH) == 3
    assert int(Severity.CRITICAL) == 4


def test_severity_lookup_by_value():
    assert Severity(1) is Severity.LOW
    assert Severity(4) is Severity.CRITICAL


def test_severity_unknown_value_raises():
    with pytest.raises(ValueError, match="99"):
        Severity(99)
