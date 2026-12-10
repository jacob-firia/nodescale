# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for node list route — structural checks on the endpoint."""

import inspect
import re

import pytest

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Sort field validation
# ---------------------------------------------------------------------------


def test_sort_fields_in_use_case_accept_camelcase() -> None:
    """Verify sort field names in list_devices use case use camelCase convention."""
    from src.core.devices.use_cases.queries.list_devices import _sort

    source = inspect.getsource(_sort)

    # Extract all sort field comparisons (sort == "..." patterns)
    sort_fields = re.findall(r'sort\s*==\s*["\'](\w+)["\']', source)

    # camelCase field names must appear in sort comparisons
    assert "primaryTemp" in sort_fields, "Sort field 'primaryTemp' not found — still using snake_case?"
    assert "nodeStatus" in sort_fields, "Sort field 'nodeStatus' not found — still using snake_case?"
    assert "lastSeen" in sort_fields, "Sort field 'lastSeen' not found — still using snake_case?"

    # snake_case field names must NOT appear in sort comparisons (old format)
    assert "primary_temp" not in sort_fields, "Found legacy snake_case 'primary_temp' in sort"
    assert "node_status" not in sort_fields, "Found legacy snake_case 'node_status' in sort"
    assert "last_seen" not in sort_fields, "Found legacy snake_case 'last_seen' in sort"
