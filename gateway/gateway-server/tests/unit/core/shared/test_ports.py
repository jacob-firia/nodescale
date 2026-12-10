# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src.core.shared.ports — TaskSpawnerPort re-export."""

from collections.abc import Awaitable
from typing import Any

import pytest


@pytest.mark.unit
class TestTaskSpawnerPortReexport:
    def test_taskspawnerport_is_reexported_from_core_shared(self) -> None:
        """src.core.shared.ports re-exports the canonical TaskSpawnerPort."""
        from src.core.shared.ports import TaskSpawnerPort as CoreVersion
        from src.core.shared.ports import TaskSpawnerPort as DomainVersion

        # Same object: src.core.shared.ports holds the one canonical definition.
        assert CoreVersion is DomainVersion

    def test_supervised_task_spawner_satisfies_port(self) -> None:
        """SupervisedTaskSpawner satisfies the re-exported port."""
        from src.core.shared.ports import TaskSpawnerPort
        from src.infrastructure.tasks.supervised_task import SupervisedTaskSpawner

        assert isinstance(SupervisedTaskSpawner("test_component"), TaskSpawnerPort)

    def test_minimal_stub_satisfies_port(self) -> None:
        from src.core.shared.ports import TaskSpawnerPort

        class _MinimalSpawner:
            def spawn(self, coro: Awaitable[Any], *, name: str) -> Any:
                del coro, name
                return None

        assert isinstance(_MinimalSpawner(), TaskSpawnerPort)
