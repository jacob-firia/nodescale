# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Guard tests for the SourceSubsystem taxonomy."""

from __future__ import annotations

import pytest

from src.core.observability.use_cases.source_taxonomy import SourceSubsystem

pytestmark = pytest.mark.unit


def test_site_map_value() -> None:
    """The site map sends this exact string when attributing a reposition."""
    assert SourceSubsystem.SITE_MAP == "operator.site_map"
    assert SourceSubsystem.SITE_MAP.value == "operator.site_map"


def test_site_map_is_an_operator_subsystem() -> None:
    """SITE_MAP groups under the operator kind (prefix convention)."""
    assert SourceSubsystem.SITE_MAP.value.startswith("operator.")
