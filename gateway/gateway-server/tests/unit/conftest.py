# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Auto-apply the 'unit' marker to all tests under tests/unit/.

Convention: tests in tests/unit/ are unit tests. This hook
eliminates the need for per-file pytestmark = pytest.mark.unit.
"""

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "/tests/unit/" in str(item.fspath) and not any(m.name == "unit" for m in item.iter_markers()):
            item.add_marker(pytest.mark.unit)
