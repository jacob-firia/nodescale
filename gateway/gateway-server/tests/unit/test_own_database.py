# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Each pytest process boots the app on a database of its own.

The settings default, ``iot_gateway.db`` in the working directory, is the file a
developer's local gateway server keeps open. And every process that boots the
app migrates its database on first use, so two pytest-xdist workers sharing one
file meet each other's half-migrated schema: "table ... already exists",
"duplicate column name", a KeyError in the migration. The suite's conftest gives
each process, the controller and every worker, a file of its own; a ``DB_URL``
the caller set still wins.
"""

import os
from pathlib import Path

import pytest

DEFAULT_DB_URL = "sqlite:///iot_gateway.db"


def test_this_process_has_a_database_of_its_own() -> None:
    url = os.environ.get("DB_URL", DEFAULT_DB_URL)
    assert url != DEFAULT_DB_URL, "the app would boot on the working directory's iot_gateway.db"
    folder = Path(url.removeprefix("sqlite:///")).parent.name
    if not folder.startswith("gateway-tests-"):
        pytest.skip(f"DB_URL was set by the caller: {url}")
    worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
    assert folder.startswith(f"gateway-tests-{worker}-"), f"{url} is not this process's ({worker})"
